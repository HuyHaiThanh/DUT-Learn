"""Pure evidence gating and dev-set threshold calibration."""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.config import Settings
    from app.rag.retriever import Hit, RetrievalResult


@dataclass(frozen=True)
class SweepRow:
    threshold: float
    true_refusal: float
    false_refusal: float
    n_pos: int
    n_neg: int


@dataclass(frozen=True)
class SweepResult:
    threshold: float
    rows: list[SweepRow]
    auroc: float | None
    warning: str | None = None


def passes_evidence_gate(result: "RetrievalResult", threshold: float) -> bool:
    score = result.top_score
    return score is not None and score >= threshold


def gate_score(hit: "Hit", kind: str) -> float | None:
    """The score the evidence gate reads for one hit (cosine, or rerank under RG2)."""
    if kind == "page":
        return 1.0
    return hit.rerank_score if kind == "rerank" else hit.cosine


def gate_threshold(result: "RetrievalResult", settings: "Settings") -> float:
    """Threshold calibrated for the configuration that produced the result."""
    if result.gate_kind == "page":
        return 0.0  # Any text on the named page is evidence; an empty page still refuses.
    if result.gate_kind == "rerank":
        return settings.min_score_rerank
    dense = result.retriever == "dense"
    base = settings.min_score_dense if dense else settings.min_score_hybrid
    if result.chunk_context:
        own = settings.min_score_dense_ctx if dense else settings.min_score_hybrid_ctx
        return base if own is None else own
    return base


def sweep_thresholds(
    pos: list[float], neg: list[float], *, max_false_refusal: float = 0.10
) -> SweepResult:
    if not 0 <= max_false_refusal <= 1:
        raise ValueError("max_false_refusal phải thuộc [0, 1].")
    if any(not math.isfinite(score) for score in [*pos, *neg]):
        raise ValueError("Điểm cổng phải hữu hạn.")
    rows = [
        SweepRow(
            t,
            sum(score < t for score in neg) / len(neg) if neg else 0.0,
            sum(score < t for score in pos) / len(pos) if pos else 0.0,
            len(pos),
            len(neg),
        )
        for t in sorted({0.0, *pos, *neg})
    ]
    if not pos or not neg:
        return SweepResult(0.0, rows, None, "Thiếu mẫu dương hoặc âm; chưa hiệu chỉnh ngưỡng.")
    best = min(
        (row for row in rows if row.false_refusal <= max_false_refusal),
        key=lambda row: (-row.true_refusal, row.threshold),
    )
    auroc = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))
    return SweepResult(best.threshold, rows, auroc)
