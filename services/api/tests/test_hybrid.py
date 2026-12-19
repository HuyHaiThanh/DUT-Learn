import json
import unicodedata
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from query_count import count_queries
from sqlalchemy import select
from test_retrieval import world as world
from test_retrieval_cli import StubRetriever, hit, result
from test_tutor import tutor as tutor

from app.config import Settings
from app.courses.models import ClassMember
from app.main import app
from app.materials.models import Chunk, MaterialVersion
from app.rag import retriever as module
from app.rag.bm25 import BM25Cache, BM25Index, cache, terms, tokenize
from app.rag.embedder import FakeEmbedder
from app.rag.retriever import HybridRetriever, _rrf_order, get_retriever, rrf_scores
from app.tutor.router import tutor_retriever


def test_tokenizer():
    text = "CHỈ SỐ malloc p->next %d a[i] x++"
    expected = ["chỉ", "số", "malloc", "p", "->", "next", "%d", "a", "i", "x", "++"]
    assert tokenize(text) == expected
    assert tokenize(unicodedata.normalize("NFD", text)) == expected
    assert tokenize("-- == != <= >= && || << >> %f %s %c _ 123") == [
        "--",
        "==",
        "!=",
        "<=",
        ">=",
        "&&",
        "||",
        "<<",
        ">>",
        "%f",
        "%s",
        "%c",
        "_",
        "123",
    ]
    assert tokenize("chỉsố") != tokenize("chỉ số")


def test_syllable_bigrams():
    assert terms("Danh sách liên") == ["danh", "sách", "liên", "danh sách", "sách liên"]
    assert terms("x") == ["x"] and terms("") == []
    index = BM25Index(
        [
            "liên kết danh sách và sách danh mục",
            "danh sách liên kết đơn",
            "filler filler filler",
        ]
    )
    assert index.search("danh sách liên kết", 3)[0][0] == 1


def test_bm25():
    index = BM25Index(["common rare", "common common", "common", "common"])
    assert index.search("common rare", 4)[0][0] == 0
    assert BM25Index(["rare", "rare filler filler"]).search("rare", 2)[0][0] == 0
    assert index.search("missing", 5) == []
    assert BM25Index(["", ""]).search("rare", 5) == []


def test_rrf():
    a, b, c = [UUID(int=i) for i in range(1, 4)]
    chunks = {cid: Chunk(id=cid, version_id=a, ordinal=i) for i, cid in enumerate([b, a, c])}
    scores = rrf_scores([a, c], [b, c])
    assert scores[c] == pytest.approx(2 / 62)
    assert _rrf_order(scores, {cid: (c.version_id, c.ordinal) for cid, c in chunks.items()}) == [
        c,
        b,
        a,
    ]
    chunks[b].version_id = c
    assert _rrf_order(scores, {cid: (c.version_id, c.ordinal) for cid, c in chunks.items()}) == [
        c,
        a,
        b,
    ]


def test_cache_lru():
    local = BM25Cache()
    keys = [(uuid4(), 0, "student") for _ in range(33)]
    calls = []

    def build():
        calls.append(1)
        return BM25Index(["test"]), [uuid4()]

    for key in keys[:32]:
        local.get(key, build)
    first = local.get(keys[0], build)
    local.get(keys[32], build)
    assert keys[0] in local.entries and keys[1] not in local.entries
    assert local.get(keys[0], build) is first
    assert len(calls) == len(local.entries) + 1 == 33


def test_cache_skips_entry_invalidated_during_build():
    local = BM25Cache()
    key = (uuid4(), 0, "student")
    entry = (BM25Index(["test"]), [uuid4()])
    assert local.get(key, lambda: entry, lambda: False) is entry
    assert key not in local.entries


def test_validation_and_factory(monkeypatch):
    monkeypatch.setattr(module, "get_embedder", lambda settings: FakeEmbedder())
    retriever = get_retriever(Settings(retriever="hybrid"))
    assert isinstance(retriever, HybridRetriever)
    for query, k in [(" \n", 1), ("needle", 0)]:
        with pytest.raises(ValueError):
            retriever.retrieve(None, user=None, class_id=uuid4(), query=query, k=k)


def test_cli_hybrid_trace_and_thresholds(tmp_path, monkeypatch):
    questions = tmp_path / "dev.json"
    questions.write_text(
        json.dumps(
            {
                "e_r": [{"id": "p", "question": "needle", "accepted_pages": [1]}],
                "unanswerable": [{"id": "n", "question": "absent"}],
            }
        ),
        encoding="utf-8",
    )
    hybrid = replace(
        result([replace(hit(0), bm25_score=1.2, rrf_score=1 / 61)]), retriever="hybrid"
    )
    stub = StubRetriever([hybrid, replace(result([hit(0, score=0.1)]), retriever="hybrid")])
    settings_seen = []

    def factory(settings):
        settings_seen.append(settings.retriever)
        return stub

    class DB:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def scalar(self, statement):
            return SimpleNamespace(is_active=True)

    monkeypatch.setattr(module, "SessionLocal", DB)
    monkeypatch.setattr(module, "get_retriever", factory)
    monkeypatch.setattr(module, "get_settings", lambda: Settings(retriever="dense"))
    out = tmp_path / "run"
    monkeypatch.setattr(
        "sys.argv",
        [
            "retriever",
            "--class-id",
            str(uuid4()),
            "--user-email",
            "test@example.test",
            "--questions",
            str(questions),
            "--out",
            str(out),
            "--retriever",
            "hybrid",
        ],
    )
    module.main()
    assert settings_seen == ["hybrid"]
    assert (
        json.loads((out / "thresholds.json").read_text(encoding="utf-8"))["retriever"] == "hybrid"
    )
    trace = json.loads((out / "trace.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert trace["hits"][0]["bm25_score"] == 1.2
    assert trace["hits"][0]["rrf_score"] == pytest.approx(1 / 61)


def retrieve(world, **kwargs):
    db, users, classes, _ = world
    options = dict(user=users[0], class_id=classes[0].id, query="needle", k=10)
    options.update(kwargs)
    return HybridRetriever(FakeEmbedder()).retrieve(db, **options)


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
def test_i2(world, scenario):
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
    user = users[2] if scenario == "outsider" else users[3] if scenario == "admin" else users[0]
    result = retrieve(
        world, user=user, asker_role="lecturer" if scenario == "role_mismatch" else None
    )
    assert [h.chunk_id for h in result.hits] == ([chunk.id] if scenario == "published" else [])
    entries = [entry for key, entry in cache.entries.items() if key[0] == classes[0].id]
    assert (
        all(not index.search("needle", 50) for index, _ in entries)
        if scenario != "published"
        else entries
    )


def test_cache_versions_and_stale_recheck(world):
    db, users, classes, material = world
    mat, old, chunk = material()
    chunk.text = "needle"
    assert retrieve(world).hits[0].chunk_id == chunk.id
    old.status = "superseded"
    db.flush()
    new = MaterialVersion(
        material_id=mat.id,
        version_no=2,
        status="published",
        storage_key="new.txt",
        checksum_sha256="1" * 64,
        created_by=users[1].id,
    )
    db.add(new)
    db.flush()
    mat.active_version_id = new.id
    replacement = Chunk(
        version_id=new.id,
        ordinal=0,
        kind="text",
        page_index=0,
        page_index_end=0,
        char_start=0,
        char_end=6,
        text="needle",
        token_count=1,
        embedding=FakeEmbedder().embed_query("needle"),
    )
    db.add(replacement)
    classes[0].content_version += 1
    result = retrieve(world)
    assert [h.chunk_id for h in result.hits] == [replacement.id]
    assert result.hits[0].bm25_score is not None
    new.status = "revoked"  # Deliberately violate content_version invalidation.
    assert retrieve(world).hits == []


def test_cache_miss_build_skips_embeddings(world):
    db, _, _, material = world
    _, _, chunk = material()
    chunk.text = "needle"
    db.flush()
    with count_queries(db.get_bind()) as counter:
        result = retrieve(world)
    assert [h.chunk_id for h in result.hits] == [chunk.id]
    lexical = [s for s in counter.statements if "chunks.text" in s and "<=>" not in s]
    assert len(lexical) == 1
    assert "chunks.embedding" not in lexical[0]


def test_recheck_does_not_refill(world, monkeypatch):
    db, _, _, material = world
    _, _, first = material(score=0.9)
    material(score=0.5)
    original = module._dense_rows
    calls = []

    def changing(db, scope, vector, n=None, context=False):
        calls.append(n)
        if len(calls) == 2:
            version = db.get(MaterialVersion, first.version_id)
            version.status = "revoked"
            db.flush()
        return original(db, scope, vector, n, context)

    monkeypatch.setattr(module, "_dense_rows", changing)
    assert retrieve(world, k=1).hits == []
    assert calls == [50, None]


@pytest.mark.parametrize("change", ["promote", "remove"])
def test_membership_change_during_build_is_not_cached(world, monkeypatch, change):
    db, users, classes, material = world
    _, _, public = material()
    _, _, private = material(visibility="lecturers")
    public.text = private.text = "needle"
    original = module.class_role
    calls = []

    def racing(db, user, class_id):
        role = original(db, user, class_id)
        if not calls:
            member = db.scalar(
                select(ClassMember).where(
                    ClassMember.class_id == class_id, ClassMember.user_id == user.id
                )
            )
            if change == "promote":
                member.role = "lecturer"
            else:
                db.delete(member)
            db.flush()
        calls.append(role)
        return role

    monkeypatch.setattr(module, "class_role", racing)
    result = retrieve(world)
    assert calls[0] == "student" and len(calls) == 2
    assert private.id not in {h.chunk_id for h in result.hits}
    assert not [key for key in cache.entries if key[0] == classes[0].id and key[2] == "student"]


def test_role_cache_and_preferences(world):
    db, users, classes, material = world
    _, _, public = material()
    hidden, _, private = material(visibility="lecturers")
    public.text = private.text = "needle"
    assert {h.chunk_id for h in retrieve(world).hits} == {public.id}
    lecturer = retrieve(world, user=users[1])
    assert {h.chunk_id for h in lecturer.hits} == {public.id, private.id}
    assert {key[2] for key in cache.entries if key[0] == classes[0].id} == {"student", "lecturer"}
    boosted = HybridRetriever(
        FakeEmbedder(), Settings(prefer_material_bonus=0.1, prefer_page_bonus=0.1)
    )
    preferred = boosted.retrieve(
        db,
        user=users[1],
        class_id=classes[0].id,
        query="needle",
        k=10,
        prefer_material_id=hidden.id,
    )
    assert preferred.hits[0].chunk_id == private.id
    baseline = retrieve(world)
    assert retrieve(world, prefer_material_id=hidden.id).hits == baseline.hits
    second = Chunk(
        version_id=public.version_id,
        ordinal=1,
        kind="code",
        page_index=2,
        page_index_end=4,
        char_start=0,
        char_end=6,
        text="needle",
        token_count=1,
        embedding=public.embedding,
    )
    db.add(second)
    classes[0].content_version += 1
    assert (
        boosted.retrieve(
            db,
            user=users[0],
            class_id=classes[0].id,
            query="needle",
            k=10,
            prefer_material_id=preferred.hits[1].material_id,
            prefer_page_index=3,
        )
        .hits[0]
        .chunk_id
        == second.id
    )


def test_bm25_only_winner_final_cosine(world):
    db, users, classes, material = world
    documents = [material(score=0.1)] + [material(score=0.9) for _ in range(50)]
    # Pick the first version in the deterministic RRF tie order, then make its
    # embedding distant. It must fall outside dense's top 50 and win via BM25.
    rare = min((entry[2] for entry in documents), key=lambda chunk: chunk.version_id)
    original = documents[0][2]
    rare.embedding, original.embedding = original.embedding, rare.embedding
    rare.text = "needle"
    retriever = HybridRetriever(FakeEmbedder())
    options = dict(user=users[0], class_id=classes[0].id, query="needle")
    result = retriever.retrieve(db, **options, k=2)
    assert result.hits[0].chunk_id == rare.id
    assert result.hits[0].rrf_score == pytest.approx(1 / 61)
    assert result.hits[0].cosine == pytest.approx(0.1, abs=1e-6)
    assert result.top_cosine == pytest.approx(0.9, abs=1e-6)
    assert retriever.retrieve(db, **options, k=1).top_cosine == pytest.approx(0.1, abs=1e-6)
    assert set(result.timings_ms) == {"embed", "search", "bm25"}


def test_tutor_hybrid_threshold(tutor, monkeypatch):
    monkeypatch.setenv("DUT_RETRIEVER", "hybrid")
    settings = Settings(min_score_dense=1.1, min_score_hybrid=0.5)
    tutor.settings.retriever = settings.retriever
    tutor.settings.min_score_dense = settings.min_score_dense
    tutor.settings.min_score_hybrid = settings.min_score_hybrid
    monkeypatch.setattr(module, "get_embedder", lambda settings: FakeEmbedder())
    app.dependency_overrides.pop(tutor_retriever)
    response = tutor.post()
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["retriever"] == "hybrid" and data["status"] == "ok"
    assert {c["version_id"] for c in data["citations"]} <= {str(v.id) for v in tutor.versions}
    assert data["citations"]
    tutor.settings.min_score_hybrid = 1.1
    tutor.settings.min_score_dense = 0.0
    tutor.fake.messages.clear()
    data = tutor.post().json()
    assert data["status"] == "insufficient_evidence" and tutor.fake.messages == []
