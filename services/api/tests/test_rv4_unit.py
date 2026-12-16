"""RV4 embedding and input regressions without a database or model download."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import DataError

from app import db
from app.auth.schemas import LoginInput
from app.main import app
from app.rag.embedder import E5Embedder


class CharacterTokenizer:
    def encode(self, text, *, add_special_tokens=True):
        tokens = list(text.encode())
        return [0, *tokens, 1] if add_special_tokens else tokens


class LimitedModel:
    max_seq_length = 512
    tokenizer = CharacterTokenizer()

    def __init__(self):
        self.inputs = []

    def encode(self, texts, **kwargs):
        # Match SentenceTransformer tokenization: special tokens share the limit.
        self.inputs = [
            [
                0,
                *self.tokenizer.encode(text, add_special_tokens=False)[: self.max_seq_length - 2],
                1,
            ]
            for text in texts
        ]
        return SimpleNamespace(tolist=lambda: [[1.0] + [0.0] * 383 for _ in texts])


def test_long_query_truncates_but_passages_remain_strict(monkeypatch):
    model = LimitedModel()
    monkeypatch.setattr(E5Embedder, "_models", {"rv4-test": model})
    embedder = E5Embedder("rv4-test")
    question = "x+=1;" * 400
    assert len(question) == 2000
    assert embedder.count_tokens("query: " + question) > 512
    assert len(embedder.embed_query(question)) == 384
    assert len(model.inputs[0]) == 512
    assert model.inputs[0][:8] == [0, *b"query: "]
    assert model.inputs[0][-1] == 1
    assert question == "x+=1;" * 400
    with pytest.raises(ValueError, match="512"):
        embedder.embed_passages([question])
    assert len(embedder.embed_passages(["short"])[0]) == 384


@pytest.mark.parametrize("field", ["email", "password"])
def test_login_nul_rejected_before_sql(client, monkeypatch, field):
    factory = MagicMock()
    monkeypatch.setattr(db, "SessionLocal", factory)
    session = factory.return_value.__enter__.return_value
    values = {"email": "a@x.vn", "password": "password"}
    values[field] = "a\x00@x.vn"
    response = client.post("/api/auth/login", json=values, headers={"X-DUT-CSRF": "1"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    session.execute.assert_not_called()
    session.scalar.assert_not_called()
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        LoginInput(**values)


def test_data_error_rolls_back_and_returns_validation_error(client, monkeypatch):
    factory = MagicMock()
    session = factory.return_value.__enter__.return_value
    session.execute.side_effect = DataError("private SQL", {}, ValueError("private NUL"))
    monkeypatch.setattr(db, "SessionLocal", factory)
    from app.deps import get_current_user

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=None)
    try:
        # The health endpoint handles SQLAlchemyError itself; use a DB-backed list instead.
        response = client.get("/api/classes")
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "validation_error"
        assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
        assert "private" not in response.text
        session.rollback.assert_called_once_with()
    finally:
        app.dependency_overrides.clear()
