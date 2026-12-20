"""RG2: cross-encoder reranking over scoped candidates and the rerank-score gate."""

import json
from dataclasses import asdict, replace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_retrieval import world as world  # noqa: F401
from test_tutor import tutor as tutor  # noqa: F401

from app.config import Settings
from app.main import app
from app.materials.models import Material, MaterialVersion
from app.rag import retriever as module
from app.rag.embedder import FakeEmbedder
from app.rag.rerank import FakeReranker, RerankerUnavailable
from app.rag.retriever import (
    AnswerableQuestion,
    DenseRetriever,
    Hit,
    HybridRetriever,
    Question,
    QuestionFile,
    RerankingRetriever,
    RetrievalResult,
    config_label,
    get_retriever,
    run_questions,
)
from app.rag.threshold import (
    gate_score,
    gate_threshold,
    passes_evidence_gate,
    sweep_thresholds,
)
from app.tutor.budget import estimate_tokens
from app.tutor.models import ChatMessage, ChatSession
from app.tutor.prompt import build_prompt
from app.tutor.router import tutor_retriever
from app.tutor.schemas import AskRequest
from app.tutor.service import INSUFFICIENT, ask

MATERIAL = [uuid4(), uuid4()]


def hit(rank: int, text: str, *, material: int = 0, cosine: float = 0.8, page: int = 0) -> Hit:
    return Hit(
        chunk_id=uuid4(),
        version_id=uuid4(),
        material_id=MATERIAL[material],
        material_title="Synthetic",
        kind="text",
        page_index=page,
        page_index_end=page,
        page_label=str(page + 1),
        char_start=0,
        char_end=len(text),
        text=text,
        rank=rank,
        cosine=cosine,
        section_path="Chương needle" if material else None,
    )


class Fixed:
    """Base retriever stub: returns the given hits, truncated to the requested k."""

    def __init__(self, hits: list[Hit], chunk_context: bool = False) -> None:
        self.hits, self.chunk_context, self.calls = hits, chunk_context, []

    def retrieve(self, db, **kwargs):
        self.calls.append(kwargs)
        hits = self.hits[: kwargs["k"]]
        return RetrievalResult(
            hits,
            "hybrid",
            max((h.cosine for h in hits), default=None),
            {"embed": 1.0, "search": 2.0},
            self.chunk_context,
        )


class Scores:
    model_name = "fixed-scores"

    def __init__(self, by_text: dict[str, float]) -> None:
        self.by_text, self.seen = by_text, []

    def score(self, query, passages):
        self.seen.append(passages)
        return [self.by_text[p] for p in passages]


def rerank(base, reranker, k=5, settings=None, **kwargs):
    return RerankingRetriever(base, reranker, settings or Settings()).retrieve(
        None, user=None, class_id=uuid4(), query="needle", k=k, **kwargs
    )


def test_reorders_by_score_ties_keep_retrieval_rank():
    hits = [hit(1, "a"), hit(2, "b"), hit(3, "c"), hit(4, "d")]
    base = Fixed(hits)
    result = rerank(base, Scores({"a": 0.2, "b": 0.9, "c": 0.5, "d": 0.5}), k=3)
    assert [h.text for h in result.hits] == ["b", "c", "d"]
    assert [h.rank for h in result.hits] == [1, 2, 3]
    assert [h.retrieval_rank for h in result.hits] == [2, 3, 4]
    assert [h.rerank_score for h in result.hits] == [0.9, 0.5, 0.5]
    assert base.calls[0]["k"] == 10  # max(rerank_candidates, k)
    assert result.gate_kind == "rerank" and result.top_score == 0.9
    assert result.reranker == "fixed-scores" and config_label(result) == "hybrid+rerank"
    assert set(result.timings_ms) == {"embed", "search", "rerank"}


def test_preference_changes_order_not_gate_score():
    hits = [hit(1, "a"), hit(2, "b", material=1, page=3)]
    scores = Scores({"a": 0.6, "b": 0.59})
    plain = rerank(Fixed(hits), scores)
    preferred = rerank(Fixed(hits), scores, prefer_material_id=MATERIAL[1], prefer_page_index=3)
    assert [h.text for h in plain.hits] == ["a", "b"]
    assert [h.text for h in preferred.hits] == ["b", "a"]
    assert preferred.hits[0].rerank_score == 0.59
    assert plain.top_score == preferred.top_score == 0.6


def test_never_adds_chunks_and_respects_k():
    hits = [hit(i, f"t{i}") for i in range(1, 8)]
    result = rerank(Fixed(hits), FakeReranker(), k=3, settings=Settings(rerank_candidates=5))
    assert len(result.hits) == 3
    assert {h.chunk_id for h in result.hits} <= {h.chunk_id for h in hits[:5]}
    empty = rerank(Fixed([]), FakeReranker())
    assert empty.hits == [] and empty.top_score is None and empty.top_cosine is None
    assert not passes_evidence_gate(empty, 0.0)


def test_context_flag_scores_section_path_with_text():
    scores = Scores({"a": 0.1, "Chương needle\nb": 0.2})
    rerank(Fixed([hit(1, "a"), hit(2, "b", material=1)], chunk_context=True), scores)
    assert scores.seen == [["a", "Chương needle\nb"]]
    plain = Scores({"a": 0.1, "b": 0.2})
    rerank(Fixed([hit(1, "a"), hit(2, "b", material=1)]), plain)
    assert plain.seen == [["a", "b"]]


@pytest.mark.parametrize("bad", [[0.1], [float("nan"), 0.2]])
def test_malformed_scores_are_unavailable(bad):
    class Broken:
        model_name = "broken"

        def score(self, query, passages):
            return bad

    with pytest.raises(RerankerUnavailable):
        rerank(Fixed([hit(1, "a"), hit(2, "b")]), Broken())


def test_fake_reranker_is_deterministic_and_bounded():
    scores = FakeReranker().score("Con trỏ là gì", ["con trỏ", "mảng", "là gì con trỏ"])
    assert scores == [0.5, 0.0, 1.0]
    assert FakeReranker().score("", ["x"]) == [0.0]


def test_gate_score_kinds():
    h = replace(hit(1, "a", cosine=0.85), rerank_score=0.3)
    assert gate_score(h, "cosine") == 0.85 and gate_score(h, "rerank") == 0.3
    assert gate_score(hit(1, "a"), "rerank") is None
    cosine = RetrievalResult([h], "dense", 0.85, {})
    assert cosine.top_score == 0.85
    assert passes_evidence_gate(cosine, 0.85) and not passes_evidence_gate(cosine, 0.86)
    reranked = replace(cosine, gate_kind="rerank")
    assert reranked.top_score == 0.3 and not passes_evidence_gate(reranked, 0.31)


def test_gate_threshold_follows_the_configuration():
    settings = Settings(
        min_score_dense=0.1,
        min_score_hybrid=0.2,
        min_score_dense_ctx=0.3,
        min_score_hybrid_ctx=0.4,
        min_score_rerank=0.5,
    )
    base = RetrievalResult([], "dense", None, {})
    cases = [
        (base, 0.1),
        (replace(base, retriever="hybrid"), 0.2),
        (replace(base, chunk_context=True), 0.3),
        (replace(base, retriever="hybrid", chunk_context=True), 0.4),
        (replace(base, retriever="hybrid", chunk_context=True, gate_kind="rerank"), 0.5),
    ]
    assert [gate_threshold(result, settings) for result, _ in cases] == [t for _, t in cases]
    unset = Settings(min_score_dense=0.1, min_score_hybrid=0.2)
    assert gate_threshold(replace(base, chunk_context=True), unset) == 0.1
    assert gate_threshold(replace(base, retriever="hybrid", chunk_context=True), unset) == 0.2


def test_get_retriever_wraps_only_when_enabled(monkeypatch):
    monkeypatch.setattr(module, "get_embedder", lambda settings: FakeEmbedder())
    assert isinstance(get_retriever(Settings(retriever="hybrid")), HybridRetriever)
    wrapped = get_retriever(Settings(retriever="dense", reranker="bge"))
    assert isinstance(wrapped, RerankingRetriever) and isinstance(wrapped.base, DenseRetriever)
    assert wrapped.reranker.model_name == "BAAI/bge-reranker-v2-m3"  # not loaded until used


def questions() -> QuestionFile:
    return QuestionFile(
        e_r=[
            AnswerableQuestion(id="R1", question="q1", accepted_pages=[1]),
            AnswerableQuestion(id="R2", question="q2", accepted_pages=[2]),
        ],
        unanswerable=[Question(id="U1", question="q3")],
    )


class PerQuestion:
    def __init__(self, cosines: dict[str, float]) -> None:
        self.cosines = cosines

    def retrieve(self, db, **kwargs):
        cosine = self.cosines[kwargs["query"]]
        hits = [hit(1, kwargs["query"], cosine=cosine)]
        return RetrievalResult(hits, "dense", cosine, {})


def test_sweep_on_top_score_matches_cosine_without_reranker(tmp_path):
    cosines = {"q1": 0.9, "q2": 0.7, "q3": 0.8}
    run_questions(
        None,
        retriever=PerQuestion(cosines),
        user=None,
        class_id=uuid4(),
        questions=questions(),
        k=5,
        out=tmp_path,
    )
    saved = json.loads((tmp_path / "thresholds.json").read_text("utf-8"))
    expected = asdict(sweep_thresholds([0.9, 0.7], [0.8]))
    assert saved["gate_kind"] == "cosine" and "cosine_sweep" not in saved
    assert {key: saved[key] for key in expected} == json.loads(json.dumps(expected))


def test_run_records_both_sweeps_and_rerank_metadata(tmp_path):
    cosines = {"q1": 0.9, "q2": 0.7, "q3": 0.8}
    reranked = RerankingRetriever(
        PerQuestion(cosines), Scores({"q1": 0.95, "q2": 0.6, "q3": 0.1}), Settings()
    )
    run_questions(
        None,
        retriever=reranked,
        user=None,
        class_id=uuid4(),
        questions=questions(),
        k=5,
        out=tmp_path,
    )
    saved = json.loads((tmp_path / "thresholds.json").read_text("utf-8"))
    assert saved["gate_kind"] == "rerank" and saved["auroc"] == 1.0
    assert saved["cosine_sweep"]["gate_kind"] == "cosine"
    assert saved["cosine_sweep"]["auroc"] == 0.5
    run = json.loads((tmp_path / "run.json").read_text("utf-8"))
    assert run["reranker"] == "fixed-scores" and run["rerank_candidates"] == 10
    assert run["rerank_max_length"] == 1024 and "rerank_device" in run
    trace = json.loads((tmp_path / "trace.jsonl").read_text("utf-8").splitlines()[0])
    assert trace["gate_kind"] == "rerank" and trace["top_score"] == 0.95
    assert trace["candidate_spans"] == [[0, 0]]
    assert trace["hits"][0]["rerank_score"] == 0.95 and trace["hits"][0]["retrieval_rank"] == 1
    assert "section_path" not in trace["hits"][0] and "text" not in trace["hits"][0]


# PostgreSQL


@pytest.mark.parametrize("retriever", ["dense", "hybrid"])
@pytest.mark.parametrize(
    "scenario",
    [
        "published",
        "other_class",
        "lecturers",
        "superseded",
        "revoked",
        "closed",
        "outsider",
        "admin",
        "role_mismatch",
    ],
)
def test_i2_with_reranker(world, retriever, scenario):  # noqa: F811
    db, users, classes, material = world
    mat, version, chunk = material()
    chunk.text = "needle"
    if scenario == "other_class":
        mat.class_id = classes[1].id
    if scenario == "lecturers":
        mat.visibility = "lecturers"
    if scenario in {"superseded", "revoked"}:
        version.status = scenario
    if scenario == "closed":
        classes[0].status = "closed"
    db.flush()
    user = users[2] if scenario == "outsider" else users[3] if scenario == "admin" else users[0]
    cls = DenseRetriever if retriever == "dense" else HybridRetriever
    reranker = FakeReranker()
    result = RerankingRetriever(cls(FakeEmbedder()), reranker).retrieve(
        db,
        user=user,
        class_id=classes[0].id,
        query="needle",
        k=10,
        asker_role="lecturer" if scenario == "role_mismatch" else None,
    )
    assert [h.chunk_id for h in result.hits] == ([chunk.id] if scenario == "published" else [])
    if scenario == "published":
        assert result.hits[0].rerank_score == 1.0 and result.top_score == 1.0
    else:
        assert result.top_score is None and not passes_evidence_gate(result, 0.0)


@pytest.mark.parametrize("where", ["other_class", "lecturers"])
def test_out_of_scope_preference_changes_nothing(world, where):  # noqa: F811
    db, users, classes, material = world
    _, _, first = material(score=0.9)
    _, _, second = material(score=0.8)
    first.text, second.text = "needle a", "needle b"
    hidden, _, _ = (
        material(classroom=classes[1])
        if where == "other_class"
        else material(visibility="lecturers")
    )
    db.flush()
    retriever = RerankingRetriever(HybridRetriever(FakeEmbedder()), FakeReranker())
    options = dict(user=users[0], class_id=classes[0].id, query="needle", k=10)
    plain = retriever.retrieve(db, **options)
    preferred = retriever.retrieve(db, **options, prefer_material_id=hidden.id, prefer_page_index=0)
    assert [h.chunk_id for h in preferred.hits] == [h.chunk_id for h in plain.hits]
    assert [h.rerank_score for h in preferred.hits] == [h.rerank_score for h in plain.hits]
    assert hidden.id not in {h.material_id for h in preferred.hits}
    assert preferred.top_score == plain.top_score


def use(tutor, reranker, *, retriever="dense"):  # noqa: F811
    tutor.settings.retriever = retriever
    cls = DenseRetriever if retriever == "dense" else HybridRetriever
    wrapped = RerankingRetriever(cls(FakeEmbedder(), tutor.settings), reranker, tutor.settings)
    app.dependency_overrides[tutor_retriever] = lambda: wrapped


def assistant_messages(tutor):  # noqa: F811
    return tutor.db.scalar(
        select(func.count())
        .select_from(ChatMessage)
        .join(ChatSession)
        .where(ChatSession.user_id == tutor.users[0].id)
    )


def test_tutor_labels_hybrid_rerank_and_gates_on_rerank_score(tutor):  # noqa: F811
    # The cosine thresholds no longer apply once the gate reads the rerank score.
    tutor.settings.min_score_hybrid = 1.01
    use(tutor, Scores({"Synthetic source 0": 0.7, "Synthetic source 1": 0.4}), retriever="hybrid")
    response = tutor.post()
    assert response.status_code == 200, response.text
    assert response.json()["retriever"] == "hybrid+rerank"
    assert response.json()["status"] == "ok" and len(tutor.fake.messages) == 1
    stored = tutor.db.get(ChatMessage, UUID(response.json()["message_id"]))
    assert stored.retriever == "hybrid+rerank"

    tutor.settings.min_score_rerank = 0.71
    response = tutor.post()
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["answer"] == INSUFFICIENT and response.json()["citations"] == []
    assert len(tutor.fake.messages) == 1  # the LLM was not called again


def test_reranker_unavailable_is_503_without_messages(tutor):  # noqa: F811
    class Down:
        model_name = "down"

        def score(self, query, passages):
            raise RerankerUnavailable

    use(tutor, Down())
    response = tutor.post()
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "reranker_unavailable"
    assert response.json()["error"]["message"] == (
        "Mô hình xếp hạng chưa sẵn sàng. Vui lòng thử lại sau."
    )
    assert assistant_messages(tutor) == 0 and tutor.fake.messages == []


def test_revoked_while_scoring_is_source_changed(tutor, test_engine):  # noqa: F811
    class Revoking(FakeReranker):
        def score(self, query, passages):
            with Session(test_engine) as concurrent:
                for version_id in [v.id for v in tutor.versions]:
                    version = concurrent.get(MaterialVersion, version_id)
                    material = concurrent.get(Material, version.material_id)
                    version.status = "revoked"
                    material.active_version_id = None
                concurrent.commit()
            return super().score(query, passages)

    use(tutor, Revoking())
    response = tutor.post()
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "source_changed"
    stored = tutor.db.scalar(
        select(ChatMessage)
        .join(ChatSession)
        .where(ChatSession.user_id == tutor.users[0].id, ChatMessage.role == "assistant")
    )
    assert stored.content is None and stored.error_code == "source_changed"


@pytest.mark.parametrize(("threshold", "status"), [(0.5, "insufficient_evidence"), (0.2, "ok")])
def test_gate_rechecked_after_budget_on_rerank_score(tutor, threshold, status):  # noqa: F811
    """The preferred chunk ranks first but scores low; the high scorer is cut by the budget."""
    tutor.settings.prefer_material_bonus = 1.0
    tutor.settings.min_score_rerank = threshold
    reranker = Scores({"Synthetic source 0": 0.9, "Synthetic source 1": 0.3})
    wrapped = RerankingRetriever(
        DenseRetriever(FakeEmbedder(), tutor.settings), reranker, tutor.settings
    )
    first = wrapped.retrieve(
        tutor.db,
        user=tutor.users[0],
        class_id=tutor.classes[0].id,
        query="needle",
        k=5,
        prefer_material_id=tutor.materials[1].id,
    )
    assert [h.text for h in first.hits] == ["Synthetic source 1", "Synthetic source 0"]
    assert first.top_score == 0.9
    one = estimate_tokens(build_prompt(first.hits[:1], "needle", "answer"), tutor.settings)
    tutor.settings.llm_num_ctx = int(one * 1.15 + tutor.settings.llm_max_tokens) + 1
    outcome = ask(
        tutor.db,
        user=tutor.users[0],
        data=AskRequest(
            class_id=tutor.classes[0].id,
            question="needle",
            mode="answer",
            material_id=tutor.materials[1].id,
        ),
        retriever=wrapped,
        llm=tutor.fake,
        settings=tutor.settings,
        request_id="rerank-gate-after-budget",
    )
    assert outcome.error is None
    assert outcome.response.status == status
    assert len(tutor.fake.messages) == (1 if status == "ok" else 0)
