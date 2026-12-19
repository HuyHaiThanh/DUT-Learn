"""Cross-encoder scoring boundary for RG2 reranking; unit tests never load the model."""

import logging
import math
import threading
from typing import Any, Protocol

from app.config import Settings

logger = logging.getLogger(__name__)


class RerankerUnavailable(Exception):
    """The reranking model could not be loaded or executed."""


class Reranker(Protocol):
    model_name: str

    def score(self, query: str, passages: list[str]) -> list[float]:
        """Return one relevance score in [0, 1] per passage, in input order."""
        ...


def _tokens(text: str) -> set[str]:
    return set(text.casefold().split())


class FakeReranker:
    """Deterministic test double: share of query tokens found in the passage."""

    model_name = "fake-overlap"

    def score(self, query: str, passages: list[str]) -> list[float]:
        wanted = _tokens(query)
        return [len(wanted & _tokens(p)) / len(wanted) if wanted else 0.0 for p in passages]


class CrossEncoderReranker:
    # One model per (name, max_length) in this process, shared by concurrent callers.
    _models: dict[tuple[str, int], Any] = {}
    _lock = threading.RLock()

    def __init__(self, model_name: str, *, max_length: int = 1024, batch_size: int = 8) -> None:
        self.model_name = model_name
        self.max_length = max_length
        self.batch_size = batch_size

    @property
    def device(self) -> str:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"

    def _model(self) -> Any:
        key = (self.model_name, self.max_length)
        try:
            with self._lock:
                if key not in self._models:
                    import torch
                    from sentence_transformers import CrossEncoder

                    self._models[key] = CrossEncoder(
                        self.model_name,
                        max_length=self.max_length,
                        activation_fn=torch.nn.Sigmoid(),
                        device=self.device,
                    )
                return self._models[key]
        except Exception as exc:
            # Type only: library tracebacks could echo inputs.
            logger.error("Reranker model loading failed: %s", type(exc).__name__)
            raise RerankerUnavailable from exc

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        try:
            with self._lock:
                raw = self._model().predict(
                    [(query, passage) for passage in passages],
                    batch_size=self.batch_size,
                    show_progress_bar=False,
                    convert_to_numpy=True,
                )
            scores = [float(value) for value in raw]
        except RerankerUnavailable:
            raise
        except Exception as exc:
            # Never log the question or the passages, nor a traceback that could hold them.
            logger.error("Reranker execution failed: %s", type(exc).__name__)
            raise RerankerUnavailable from exc
        if len(scores) != len(passages) or not all(math.isfinite(s) for s in scores):
            logger.error("Reranker returned %s scores for %s passages", len(scores), len(passages))
            raise RerankerUnavailable
        return scores


def get_reranker(settings: Settings) -> Reranker:
    return CrossEncoderReranker(
        settings.rerank_model,
        max_length=settings.rerank_max_length,
        batch_size=settings.rerank_batch,
    )
