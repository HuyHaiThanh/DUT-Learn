"""Exact scoped dense retrieval and a retrieval-only evaluation CLI."""

import argparse
import hashlib
import json
import math
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from time import perf_counter
from typing import Literal, Protocol, TypedDict
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.config import Settings, get_settings
from app.courses.models import Class
from app.db import SessionLocal
from app.deps import class_role
from app.ingest.context import lexical_text
from app.materials.models import Chunk, Material
from app.rag.bm25 import BM25Index, cache
from app.rag.embedder import Embedder, get_embedder
from app.rag.rerank import Reranker, RerankerUnavailable, get_reranker
from app.rag.scope import scoped_chunks


@dataclass(frozen=True)
class Hit:
    chunk_id: UUID
    version_id: UUID
    material_id: UUID
    material_title: str
    kind: Literal["text", "code"]
    page_index: int
    page_index_end: int
    page_label: str | None
    char_start: int
    char_end: int
    text: str
    rank: int
    cosine: float
    bm25_score: float | None = None
    rrf_score: float | None = None
    used_in_prompt: bool = False
    # RG1 outline path; feeds the reranker's input when chunk_context is on.
    section_path: str | None = None
    # RG2: sigmoid cross-encoder score and the rank before reranking.
    rerank_score: float | None = None
    retrieval_rank: int | None = None


class Timings(TypedDict, total=False):
    embed: float
    search: float
    bm25: float
    rerank: float


@dataclass(frozen=True)
class RetrievalResult:
    hits: list[Hit]
    retriever: Literal["dense", "hybrid", "page"]
    top_cosine: float | None
    timings_ms: Timings
    # RG1: retrieval used the outline-header embedding and BM25 text.
    chunk_context: bool = False
    # RG2: reranking model name, and which score the evidence gate reads.
    reranker: str | None = None
    # "page" (RV90): the asker named the page, so nothing was scored for relevance.
    gate_kind: Literal["cosine", "rerank", "page"] = "cosine"
    # RG2 evaluation: page spans of all reranked candidates in retrieval order, so a
    # relevant candidate the reranker dropped below k is visible in the trace.
    candidate_spans: list[tuple[int, int]] | None = None

    @property
    def top_score(self) -> float | None:
        """Best gate score over the hits: rerank score when reranked, else top cosine."""
        if self.gate_kind == "page":
            return 1.0 if self.hits else None
        if self.gate_kind == "rerank":
            return max(
                (h.rerank_score for h in self.hits if h.rerank_score is not None), default=None
            )
        return self.top_cosine


def config_label(result: RetrievalResult) -> str:
    """Configuration label stored in chat_messages.retriever and returned by /tutor/ask."""
    return (
        result.retriever
        + ("+ctx" if result.chunk_context else "")
        + ("+rerank" if result.reranker else "")
    )


class Retriever(Protocol):
    def retrieve(
        self,
        db: Session,
        *,
        user: User,
        class_id: UUID,
        query: str,
        k: int,
        asker_role: str | None = None,
        prefer_material_id: UUID | None = None,
        prefer_page_index: int | None = None,
    ) -> RetrievalResult: ...


def _validate(query: str, k: int) -> str:
    query = query.strip()
    if not query:
        raise ValueError("Câu hỏi không được rỗng.")
    if k <= 0:
        raise ValueError("k phải lớn hơn 0.")
    return query


Row = tuple[Chunk, UUID, str, float]


def _dense_rows(
    db: Session,
    scope: Select[Chunk],
    vector: list[float],
    n: int | None = None,
    context: bool = False,
) -> list[Row]:
    distance = (
        # A version ingested before RG1 and not yet backfilled falls back to the plain vector.
        func.coalesce(
            Chunk.embedding_ctx.cosine_distance(vector), Chunk.embedding.cosine_distance(vector)
        )
        if context
        else Chunk.embedding.cosine_distance(vector)
    )
    statement = scope.add_columns(Material.id, Material.title, distance.label("distance"))
    statement = statement.order_by(distance, Chunk.version_id, Chunk.ordinal)
    if n is not None:
        statement = statement.limit(n)
    return [(row[0], row[1], row[2], row[3]) for row in db.execute(statement)]


def rrf_scores(dense: list[UUID], lexical: list[UUID]) -> dict[UUID, float]:
    scores: dict[UUID, float] = {}
    for ranking in (dense, lexical):
        for rank, chunk_id in enumerate(ranking, 1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (60 + rank)
    return scores


def _rrf_order(scores: dict[UUID, float], ties: dict[UUID, tuple[UUID, int]]) -> list[UUID]:
    return sorted(scores, key=lambda cid: (-scores[cid], *ties[cid]))


class DenseRetriever:
    def __init__(self, embedder: Embedder, settings: Settings | None = None) -> None:
        self.embedder = embedder
        self.settings = settings or get_settings()

    def retrieve(
        self,
        db: Session,
        *,
        user: User,
        class_id: UUID,
        query: str,
        k: int,
        asker_role: str | None = None,
        prefer_material_id: UUID | None = None,
        prefer_page_index: int | None = None,
    ) -> RetrievalResult:
        query = _validate(query, k)
        start = perf_counter()
        vector = self.embedder.embed_query(query)
        embedded = perf_counter()
        scope = scoped_chunks(db, user=user, class_id=class_id, asker_role=asker_role)
        # Validate preferences through the same SQL boundary, never by fetching a material.
        preferred = (
            prefer_material_id is not None
            and db.scalar(
                scope.with_only_columns(Chunk.id).where(Material.id == prefer_material_id).limit(1)
            )
            is not None
        )
        context = self.settings.chunk_context
        rows = _dense_rows(db, scope, vector, max(k, 20) if preferred else k, context)
        if preferred:

            def ranking(row: tuple[Chunk, UUID, str, float]) -> tuple[float, UUID, int]:
                chunk, material_id, _, dist = row
                bonus = 0.0
                if material_id == prefer_material_id:
                    bonus += self.settings.prefer_material_bonus
                    if (
                        prefer_page_index is not None
                        and chunk.page_index <= prefer_page_index <= chunk.page_index_end
                    ):
                        bonus += self.settings.prefer_page_bonus
                return (-(1 - dist + bonus), chunk.version_id, chunk.ordinal)

            rows.sort(key=ranking)
        hits = [
            Hit(
                chunk_id=chunk.id,
                version_id=chunk.version_id,
                material_id=material_id,
                material_title=title,
                kind=chunk.kind,
                page_index=chunk.page_index,
                page_index_end=chunk.page_index_end,
                page_label=chunk.page_label,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                text=chunk.text,
                rank=rank,
                cosine=float(1 - dist),
                section_path=chunk.section_path,
            )
            for rank, (chunk, material_id, title, dist) in enumerate(rows[:k], 1)
        ]
        return RetrievalResult(
            hits,
            "dense",
            max((hit.cosine for hit in hits), default=None),
            {"embed": (embedded - start) * 1000, "search": (perf_counter() - embedded) * 1000},
            context,
        )


class HybridRetriever(DenseRetriever):
    def retrieve(
        self,
        db: Session,
        *,
        user: User,
        class_id: UUID,
        query: str,
        k: int,
        asker_role: str | None = None,
        prefer_material_id: UUID | None = None,
        prefer_page_index: int | None = None,
    ) -> RetrievalResult:
        query = _validate(query, k)
        start = perf_counter()
        vector = self.embedder.embed_query(query)
        embedded = perf_counter()
        scope = scoped_chunks(db, user=user, class_id=class_id, asker_role=asker_role)
        n = max(50, k)
        context = self.settings.chunk_context
        dense = _dense_rows(db, scope, vector, n, context)
        lexical_start = perf_counter()
        # Resolve the actual membership; asker_role can narrow but never widen I2.
        role = class_role(db, user, class_id)
        version = db.scalar(select(Class.content_version).where(Class.id == class_id))
        # The context flag changes the indexed text, so it is part of the cache key.
        scope_key = ("lecturer" if role == "lecturer" else "student") + ("+ctx" if context else "")

        def build(source: Select[Chunk] = scope) -> tuple[BM25Index, list[UUID]]:
            # Lexical scoring needs text and citation metadata only; skip the
            # embedding column, which dominates the row size on a cache miss.
            rows = db.execute(
                source.with_only_columns(
                    Chunk.id,
                    Chunk.version_id,
                    Chunk.ordinal,
                    Material.id,
                    Chunk.page_index,
                    Chunk.page_index_end,
                    Chunk.section_path,
                    Chunk.text,
                ).order_by(Chunk.version_id, Chunk.ordinal)
            ).all()
            index = BM25Index([lexical_text(row[6], row[7]) if context else row[7] for row in rows])
            index.metadata = {row[0]: (row[1], row[2], row[3], row[4], row[5]) for row in rows}
            return index, [row[0] for row in rows]

        # Do not populate a shared cache with a deliberately narrowed empty scope.
        if role is None or (asker_role is not None and role != asker_role) or version is None:
            index, ids = build()
        else:
            # Pin the shared entry to the role it is keyed by, and store it only if
            # that role still holds after the build (membership does not bump
            # content_version, so a racing promotion/removal must not be cached).
            pinned = scoped_chunks(db, user=user, class_id=class_id, asker_role=role)
            index, ids = cache.get(
                (class_id, version, scope_key),
                lambda: build(pinned),
                lambda: class_role(db, user, class_id) == role,
            )
        lexical = {ids[i]: score for i, score in index.search(query, n)}
        lexical_ms = (perf_counter() - lexical_start) * 1000
        scores = rrf_scores([row[0].id for row in dense], list(lexical))
        metadata = dict(index.metadata)
        metadata.update(
            {
                c.id: (c.version_id, c.ordinal, mid, c.page_index, c.page_index_end)
                for c, mid, _, _ in dense
            }
        )
        preferred = (
            prefer_material_id is not None
            and db.scalar(
                scope.with_only_columns(Chunk.id).where(Material.id == prefer_material_id).limit(1)
            )
            is not None
        )
        if preferred:
            for cid in scores:
                _, _, material_id, first, last = metadata[cid]
                if material_id == prefer_material_id:
                    scores[cid] += self.settings.prefer_material_bonus / 60
                    if prefer_page_index is not None and first <= prefer_page_index <= last:
                        scores[cid] += self.settings.prefer_page_bonus / 60
        selected = _rrf_order(scores, {cid: (meta[0], meta[1]) for cid, meta in metadata.items()})[
            :k
        ]
        # Rebuild I2 immediately before returning. Never refill removed candidates.
        final_scope = scoped_chunks(db, user=user, class_id=class_id, asker_role=asker_role)
        rows = (
            _dense_rows(db, final_scope.where(Chunk.id.in_(selected)), vector, context=context)
            if selected
            else []
        )
        by_id = {row[0].id: row for row in rows}
        hits: list[Hit] = []
        for cid in selected:
            if cid not in by_id:
                continue
            chunk, material_id, title, distance = by_id[cid]
            hits.append(
                Hit(
                    chunk_id=cid,
                    version_id=chunk.version_id,
                    material_id=material_id,
                    material_title=title,
                    kind=chunk.kind,
                    page_index=chunk.page_index,
                    page_index_end=chunk.page_index_end,
                    page_label=chunk.page_label,
                    char_start=chunk.char_start,
                    char_end=chunk.char_end,
                    text=chunk.text,
                    rank=len(hits) + 1,
                    cosine=float(1 - distance),
                    bm25_score=lexical.get(cid),
                    rrf_score=scores[cid],
                    section_path=chunk.section_path,
                )
            )
        return RetrievalResult(
            hits,
            "hybrid",
            max((h.cosine for h in hits), default=None),
            {
                "embed": (embedded - start) * 1000,
                "search": (perf_counter() - embedded) * 1000,
                "bm25": lexical_ms,
            },
            context,
        )


class RerankingRetriever:
    """RG2: reorder the base retriever's scoped candidates with a cross-encoder.

    The base result has already passed the base retriever's final I2 re-check, so
    this step only reorders and truncates those hits; it never fetches a chunk.
    """

    def __init__(self, base: Retriever, reranker: Reranker, settings: Settings | None = None):
        self.base = base
        self.reranker = reranker
        self.settings = settings or get_settings()

    def retrieve(
        self,
        db: Session,
        *,
        user: User,
        class_id: UUID,
        query: str,
        k: int,
        asker_role: str | None = None,
        prefer_material_id: UUID | None = None,
        prefer_page_index: int | None = None,
    ) -> RetrievalResult:
        query = _validate(query, k)
        base = self.base.retrieve(
            db,
            user=user,
            class_id=class_id,
            query=query,
            k=max(self.settings.rerank_candidates, k),
            asker_role=asker_role,
            prefer_material_id=prefer_material_id,
            prefer_page_index=prefer_page_index,
        )
        started = perf_counter()
        passages = [
            lexical_text(h.section_path, h.text) if base.chunk_context else h.text
            for h in base.hits
        ]
        scores = self.reranker.score(query, passages) if passages else []
        if len(scores) != len(passages) or not all(math.isfinite(s) for s in scores):
            raise RerankerUnavailable

        def bonus(hit: Hit) -> float:
            # Every base hit is in scope, so a preferred material among them is valid.
            # The bonus changes the order only; the gate reads the raw rerank score.
            if prefer_material_id is None or hit.material_id != prefer_material_id:
                return 0.0
            extra = self.settings.prefer_material_bonus
            if (
                prefer_page_index is not None
                and hit.page_index <= prefer_page_index <= hit.page_index_end
            ):
                extra += self.settings.prefer_page_bonus
            return extra

        order = sorted(
            range(len(base.hits)),
            key=lambda i: (-(scores[i] + bonus(base.hits[i])), base.hits[i].rank),
        )[:k]
        hits = [
            replace(
                base.hits[i],
                rank=rank,
                rerank_score=scores[i],
                retrieval_rank=base.hits[i].rank,
            )
            for rank, i in enumerate(order, 1)
        ]
        timings: Timings = {**base.timings_ms, "rerank": (perf_counter() - started) * 1000}
        return replace(
            base,
            hits=hits,
            # top_cosine stays the best cosine of the hits actually returned.
            top_cosine=max((h.cosine for h in hits), default=None),
            timings_ms=timings,
            reranker=self.reranker.model_name,
            gate_kind="rerank",
            candidate_spans=[(h.page_index, h.page_index_end) for h in base.hits],
        )


def retrieve_page(
    db: Session,
    *,
    user: User,
    class_id: UUID,
    material_id: UUID,
    page_index: int,
    asker_role: str,
) -> RetrievalResult:
    """RV90: every in-scope chunk touching one page, in reading order (no ranking)."""
    start = perf_counter()
    rows = db.execute(
        scoped_chunks(db, user=user, class_id=class_id, asker_role=asker_role)
        .add_columns(Material.title)
        .where(
            Material.id == material_id,
            Chunk.page_index <= page_index,
            Chunk.page_index_end >= page_index,
        )
        .order_by(Chunk.ordinal)
    ).all()
    pairs: list[tuple[Chunk, str]] = [(row[0], row[1]) for row in rows]
    hits = [
        Hit(
            chunk_id=chunk.id,
            version_id=chunk.version_id,
            material_id=material_id,
            material_title=title,
            kind=chunk.kind,
            page_index=chunk.page_index,
            page_index_end=chunk.page_index_end,
            page_label=chunk.page_label,
            char_start=chunk.char_start,
            char_end=chunk.char_end,
            text=chunk.text,
            rank=rank,
            cosine=0.0,
            section_path=chunk.section_path,
        )
        for rank, (chunk, title) in enumerate(pairs, 1)
    ]
    return RetrievalResult(
        hits, "page", None, {"search": (perf_counter() - start) * 1000}, gate_kind="page"
    )


def get_retriever(settings: Settings) -> Retriever:
    base: Retriever
    if settings.retriever == "hybrid":
        base = HybridRetriever(get_embedder(settings), settings)
    else:
        base = DenseRetriever(get_embedder(settings), settings)
    if settings.reranker == "bge":
        return RerankingRetriever(base, get_reranker(settings), settings)
    return base


class Question(BaseModel):
    id: str
    question: str = Field(min_length=1)


class AnswerableQuestion(Question):
    accepted_pages: list[int] = Field(min_length=1)


class QuestionFile(BaseModel):
    e_r: list[AnswerableQuestion]
    unanswerable: list[Question] = Field(default_factory=list)


def first_relevant_rank(spans: Iterable[tuple[int, int]], accepted_pages: list[int]) -> int | None:
    """Return the first relevant chunk rank within the first ten retrieved chunks."""
    for rank, (start, end) in enumerate(spans, 1):
        if rank > 10:
            break
        if any(start + 1 <= page <= end + 1 for page in accepted_pages):
            return rank
    return None


def context_precision(
    spans: Iterable[tuple[int, int]], accepted_pages: list[int], k: int = 5
) -> float:
    """Rank-weighted precision of the first k chunks (RG3, CP@k).

    rel_i = 1 when chunk i's page span intersects accepted_pages (the same rule as
    first_relevant_rank). CP@k = sum(precision@i * rel_i) / sum(rel_i); 0.0 when no
    chunk among the first k is relevant.
    """
    if k <= 0:
        raise ValueError("k phải lớn hơn 0.")
    relevant = 0
    total = 0.0
    for rank, (start, end) in enumerate(spans, 1):
        if rank > k:
            break
        if any(start + 1 <= page <= end + 1 for page in accepted_pages):
            relevant += 1
            total += relevant / rank
    return total / relevant if relevant else 0.0


def page_metrics(result: RetrievalResult, accepted_pages: list[int]) -> tuple[float, float]:
    """Score chunks in returned order, retaining duplicate and cross-page chunks."""
    rank = first_relevant_rank(
        ((h.page_index, h.page_index_end) for h in result.hits), accepted_pages
    )
    return float(rank is not None and rank <= 5), 1 / rank if rank is not None else 0.0


def git_metadata() -> tuple[str | None, bool | None]:
    """Commit and dirty flag of the checkout containing this module (tracked files only)."""
    here = Path(__file__).resolve().parent
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=here, text=True, stderr=subprocess.DEVNULL
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain", "--untracked-files=no"],
                cwd=here,
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        )
        return commit, dirty
    except (OSError, subprocess.SubprocessError):
        return None, None


def run_questions(
    db: Session,
    *,
    retriever: Retriever,
    user: User,
    class_id: UUID,
    questions: QuestionFile,
    k: int,
    out: Path | None = None,
    dataset_hash: str | None = None,
    report_metrics: bool = True,
) -> None:
    # Local import keeps the reusable retrieval module independent of calibration.
    from app.rag.threshold import sweep_thresholds

    traces: list[dict[str, object]] = []
    version_ids: set[str] = set()
    metrics: list[tuple[float, float]] = []
    precisions: list[float] = []
    pos: list[float] = []
    neg: list[float] = []
    # With reranking on, also sweep the cosine of the same hits for comparison.
    pos_cos: list[float] = []
    neg_cos: list[float] = []
    gate_kind = "cosine"
    for question in [*questions.e_r, *questions.unanswerable]:
        result = retriever.retrieve(
            db,
            user=user,
            class_id=class_id,
            query=question.question,
            k=k,
            prefer_material_id=None,
            prefer_page_index=None,
        )
        answerable = isinstance(question, AnswerableQuestion)
        version_ids.update(str(hit.version_id) for hit in result.hits)
        gate_kind = result.gate_kind
        print(f"id={question.id} top_cosine={result.top_cosine} top_score={result.top_score}")
        if isinstance(question, AnswerableQuestion):
            metrics.append(page_metrics(result, question.accepted_pages))
            precisions.append(
                context_precision(
                    ((h.page_index, h.page_index_end) for h in result.hits),
                    question.accepted_pages,
                )
            )
            for hit in result.hits:
                print(f"  {hit.rank} page={hit.page_index + 1} {hit.cosine:.4f} {hit.text[:80]}")
        if result.top_score is not None:
            (pos if answerable else neg).append(result.top_score)
        if result.top_cosine is not None:
            (pos_cos if answerable else neg_cos).append(result.top_cosine)
        traces.append(
            {
                "id": question.id,
                "request_id": str(uuid4()),
                "retriever": result.retriever,
                "chunk_context": result.chunk_context,
                "reranker": result.reranker,
                "gate_kind": result.gate_kind,
                "top_cosine": result.top_cosine,
                "top_score": result.top_score,
                "candidate_spans": result.candidate_spans,
                "timings_ms": result.timings_ms,
                "hits": [
                    {
                        key: value
                        for key, value in asdict(hit).items()
                        if key not in {"text", "material_title", "section_path"}
                    }
                    for hit in result.hits
                ],
            }
        )
    if metrics and report_metrics:
        print(f"Hit@5={sum(m[0] for m in metrics) / len(metrics):.4f}")
        print(f"MRR@10={sum(m[1] for m in metrics) / len(metrics):.4f}")
        print(f"CP@5={sum(precisions) / len(precisions):.4f}")

    def calibrate(p: list[float], n: list[float], kind: str) -> dict[str, object]:
        if len(p) != len(questions.e_r) or len(n) != len(questions.unanswerable):
            return {
                "gate_kind": kind,
                "threshold": None,
                "warning": "Không hiệu chỉnh ngưỡng: có câu không có đoạn (top_cosine=null).",
            }
        return {"gate_kind": kind, **asdict(sweep_thresholds(p, n))}

    sweep: dict[str, object] | None = None
    if questions.e_r and questions.unanswerable:
        sweep = calibrate(pos, neg, gate_kind)
        print(json.dumps(sweep, ensure_ascii=False))
        if gate_kind == "rerank":
            sweep["cosine_sweep"] = calibrate(pos_cos, neg_cos, "cosine")
            print(json.dumps(sweep["cosine_sweep"], ensure_ascii=False))
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        with (out / "trace.jsonl").open("w", encoding="utf-8") as stream:
            for trace in traces:
                stream.write(json.dumps(trace, ensure_ascii=False, default=str) + "\n")
        commit, dirty = git_metadata()
        metadata = {
            "dataset_sha256": dataset_hash,
            "retriever": traces[0]["retriever"] if traces else get_settings().retriever,
            "chunk_context": traces[0]["chunk_context"] if traces else get_settings().chunk_context,
            "reranker": traces[0]["reranker"] if traces else None,
            **(
                {
                    "rerank_candidates": retriever.settings.rerank_candidates,
                    "rerank_max_length": retriever.settings.rerank_max_length,
                    "rerank_device": getattr(retriever.reranker, "device", None),
                }
                if isinstance(retriever, RerankingRetriever)
                else {}
            ),
            "k": k,
            "embedding_model": get_settings().embed_model,
            "created_at": datetime.now(UTC).isoformat(),
            "git_commit": commit,
            "git_dirty": dirty,
            "version_ids": sorted(version_ids),
        }
        (out / "run.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if sweep is not None:
            (out / "thresholds.json").write_text(
                json.dumps(
                    {"dataset_sha256": dataset_hash, "retriever": traces[0]["retriever"], **sweep},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )


def checkout_root(file: Path = Path(__file__)) -> Path | None:
    """Repository root when run from a checkout (services/api/app/rag/retriever.py).

    The API image copies only app/ (/app/app/rag/retriever.py), so this must not fail on import.
    """
    parents = file.resolve().parents
    return parents[4] if len(parents) > 4 else None


def split_test_dirs(data_dir: Path) -> list[Path]:
    """Where test questions live: DUT_DATA_DIR (relative paths count from services/api, as in
    RUN_DEV, not from the current directory) and the checkout's data/, used by lock_test_set.py."""
    api_dir = Path(__file__).resolve().parents[2]
    dirs = [(data_dir if data_dir.is_absolute() else api_dir / data_dir) / "evals/test"]
    if (root := checkout_root()) is not None:
        dirs.append(root / "data/evals/test")
    return [d.resolve() for d in dirs]


def locked_split_error(
    path: Path, payload: bytes, data_dir: Path, lock: Path | None = None
) -> str | None:
    """Test questions run only once their hash is locked (T18), as run_eg.py and run_hint.py do."""
    if not any(path.resolve().is_relative_to(d) for d in split_test_dirs(data_dir)):
        return None
    if lock is None and (root := checkout_root()) is not None:
        lock = root / "evals/test_lock.json"
    if lock is None or not lock.exists():
        return "Tập test chưa khóa: chạy evals/lock_test_set.py --write trước."
    try:
        expected = json.loads(lock.read_text(encoding="utf-8"))["questions"]["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return "evals/test_lock.json không đọc được: khóa lại bằng evals/lock_test_set.py --write."
    if hashlib.sha256(payload).hexdigest() != expected:
        return "File câu hỏi test khác bản đã khóa trong evals/test_lock.json."
    return None


def main() -> None:
    # Windows redirected streams can default to cp1252, which cannot print Vietnamese.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Truy xuất dense hoặc hybrid trong phạm vi lớp, không gọi LLM."
    )
    parser.add_argument("--class-id", required=True, type=UUID)
    parser.add_argument("--user-email", required=True)
    parser.add_argument("--k", type=int, default=10)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--query")
    source.add_argument("--questions", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--retriever", choices=["dense", "hybrid"])
    parser.add_argument(
        "--chunk-context",
        action=argparse.BooleanOptionalAction,
        help="RG1: dùng embedding/BM25 có tiêu đề mục lục (mặc định theo DUT_CHUNK_CONTEXT)",
    )
    parser.add_argument(
        "--reranker",
        choices=["none", "bge"],
        help="RG2: xếp hạng lại bằng cross-encoder (mặc định theo DUT_RERANKER)",
    )
    args = parser.parse_args()
    if args.k <= 0:
        parser.error("--k phải lớn hơn 0.")
    dataset_hash = None
    if args.questions:
        try:
            payload = args.questions.read_bytes()
            questions = QuestionFile.model_validate_json(payload)
            dataset_hash = hashlib.sha256(payload).hexdigest()
            if problem := locked_split_error(args.questions, payload, get_settings().data_dir):
                parser.error(problem)
            if any(p < 1 for q in questions.e_r for p in q.accepted_pages):
                parser.error("accepted_pages phải là trang PDF 1-based.")
        except (OSError, ValidationError) as exc:
            # Validation errors can contain input text; never echo them.
            parser.error(f"Không đọc được file câu hỏi hợp lệ ({type(exc).__name__}).")
    else:
        if not args.query.strip():
            parser.error("Câu hỏi không được rỗng.")
        questions = QuestionFile(
            e_r=[AnswerableQuestion(id="query", question=args.query, accepted_pages=[1])]
        )
    settings = get_settings()
    if args.retriever is not None:
        settings = settings.model_copy(update={"retriever": args.retriever})
    if args.chunk_context is not None:
        settings = settings.model_copy(update={"chunk_context": args.chunk_context})
    if args.reranker is not None:
        settings = settings.model_copy(update={"reranker": args.reranker})
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == args.user_email.strip().lower()))
        if user is None or not user.is_active:
            parser.error("Không có người dùng hợp lệ.")
        run_questions(
            db,
            retriever=get_retriever(settings),
            user=user,
            class_id=args.class_id,
            questions=questions,
            k=args.k,
            out=args.out,
            dataset_hash=dataset_hash,
            report_metrics=args.questions is not None,
        )


if __name__ == "__main__":
    main()
