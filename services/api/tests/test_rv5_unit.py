"""RV5 regressions without PostgreSQL or downloaded embedding weights."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.db import get_db
from app.deps import require_user
from app.ingest.extract import _column_order
from app.main import app
from app.rag import embedder as embedding
from app.rag.llm import get_llm_client
from app.rag.retriever import DenseRetriever
from app.tutor import service
from app.tutor.router import tutor_retriever

Unavailable = getattr(embedding, "EmbeddingUnavailable", type("Unavailable", (Exception,), {}))


def test_long_spanning_page():
    blocks = [{"bbox": (0, i * 10, 100, i * 10 + 5)} for i in range(3000)]
    assert _column_order(blocks[::-1]) == blocks


def test_columns_between_spanning_bands():
    boxes = [
        (0, 0, 100, 5),
        (0, 20, 40, 25),
        (0, 40, 40, 45),
        (60, 20, 100, 25),
        (60, 40, 100, 45),
        (0, 60, 100, 65),
    ]
    blocks = [{"bbox": box} for box in boxes]
    assert _column_order(blocks[::-1]) == blocks


@pytest.mark.parametrize("failure", [RuntimeError, OSError, ValueError])
@pytest.mark.parametrize("stage", ["load", "encode", "tokenize"])
def test_embedding_failures_are_domain_errors(monkeypatch, failure, stage):
    model = MagicMock()
    model.encode.side_effect = failure("private model path")
    model.tokenizer.encode.side_effect = failure("private tokenizer path")
    constructor = MagicMock(side_effect=failure("private download path"))
    monkeypatch.setitem(
        sys.modules, "torch", SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
    )
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=constructor)
    )
    monkeypatch.setattr(embedding.E5Embedder, "_models", {} if stage == "load" else {"rv5": model})
    embedder = embedding.E5Embedder("rv5")
    with pytest.raises(Unavailable):
        if stage == "tokenize":
            embedder.embed_passages(["short"])
        else:
            embedder.embed_query("question")


@pytest.mark.parametrize("failure", [RuntimeError, OSError])
def test_ask_embedding_failure_is_safe_503(client, monkeypatch, failure):
    model = MagicMock()
    model.encode.side_effect = failure("private provider detail")
    monkeypatch.setattr(embedding.E5Embedder, "_models", {"rv5": model})
    retriever = DenseRetriever(embedding.E5Embedder("rv5"))
    db = MagicMock()
    user = SimpleNamespace(id=uuid4())
    monkeypatch.setattr(service, "require_open_class", lambda *args: None)
    monkeypatch.setattr(service, "class_role", lambda *args: "student")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: user
    app.dependency_overrides[tutor_retriever] = lambda: retriever
    app.dependency_overrides[get_llm_client] = lambda: MagicMock()
    try:
        response = client.post(
            "/api/tutor/ask",
            json={"class_id": str(uuid4()), "question": "Question?", "mode": "answer"},
            headers={"X-DUT-CSRF": "1"},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "embedding_unavailable"
        assert (
            response.json()["error"]["message"]
            == "Mô hình tìm kiếm chưa sẵn sàng. Vui lòng thử lại sau."
        )
        assert "private" not in response.text
        db.add.assert_not_called()
        db.flush.assert_not_called()
        db.commit.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_practice_domain_failure_is_safe_503(client, monkeypatch):
    # Generation currently uses source chunks directly, without embed_query.
    # Inject the domain error at its model boundary to verify HTTP translation.
    from sqlalchemy import select

    from app.deps import get_current_user, require_class_lecturer
    from app.materials.models import Chunk
    from app.practice import generate

    class_id, material_id, version_id = uuid4(), uuid4(), uuid4()
    user = SimpleNamespace(id=uuid4())
    classroom = SimpleNamespace(id=class_id, status="open")
    material = SimpleNamespace(class_id=class_id, active_version_id=version_id, title="Source")
    version = SimpleNamespace(status="published")
    chunk = SimpleNamespace(page_label="1", text="Synthetic source")
    db, llm = MagicMock(), MagicMock()
    db.get.side_effect = [material, version]
    db.scalars.return_value.all.return_value = [chunk]
    llm.generate.side_effect = Unavailable("private provider detail")
    monkeypatch.setattr(generate, "require_class_member", lambda *args: classroom)
    monkeypatch.setattr(generate, "require_class_lecturer", lambda *args: None)
    monkeypatch.setattr(generate, "scoped_chunks", lambda *args, **kwargs: select(Chunk))
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_class_lecturer] = lambda: classroom
    app.dependency_overrides[get_llm_client] = lambda: llm
    try:
        response = client.post(
            f"/api/classes/{class_id}/practice/generate",
            json={"material_id": str(material_id), "page_from": 1, "page_to": 1, "count": 1},
            headers={"X-DUT-CSRF": "1"},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "embedding_unavailable"
        assert response.json()["error"]["message"] == (
            "Mô hình tìm kiếm chưa sẵn sàng. Vui lòng thử lại sau."
        )
        assert "private" not in response.text
        db.rollback.assert_called_once()
        db.add_all.assert_not_called()
        db.commit.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_metadata_material_constraints_and_lesson_index():
    from sqlalchemy import CheckConstraint

    from app.courses.models import Lesson
    from app.materials.models import Chunk, MaterialVersion

    for model, expected in [
        (MaterialVersion, {"ck_material_versions_status"}),
        (Chunk, {"ck_chunks_kind", "ck_chunks_page_range"}),
    ]:
        assert {
            c.name for c in model.__table__.constraints if isinstance(c, CheckConstraint)
        } == expected
    index = next(
        i
        for i in MaterialVersion.__table__.indexes
        if i.name == "ux_material_versions_one_published"
    )
    assert index.unique
    assert [c.name for c in index.columns] == ["material_id"]
    assert str(index.dialect_options["postgresql"]["where"]) == "status = 'published'"
    index = next(i for i in Lesson.__table__.indexes if i.name == "ix_lessons_class_id")
    assert [c.name for c in index.columns] == ["class_id", "position"]


def test_xy_cut_with_many_side_by_side_blocks_does_not_recurse():
    from app.ingest.extract import _column_order

    blocks = [{"bbox": (4 * i, 0, 4 * i + 1, 5), "id": i} for i in range(3000)]
    assert [b["id"] for b in _column_order(list(reversed(blocks)))] == list(range(3000))
