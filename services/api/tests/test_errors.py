import pytest
from fastapi.testclient import TestClient
from psycopg.errors import ForeignKeyViolation, UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_db
from app.main import app


def test_not_found(client: TestClient) -> None:
    response = client.get("/api/missing")
    assert response.status_code == 404
    error = response.json()["error"]
    assert set(error) == {"code", "message", "request_id"}
    assert error["code"] == "not_found"
    assert error["message"] == "Không tìm thấy tài nguyên."
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_csrf_required(client: TestClient) -> None:
    response = client.post("/api/missing")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_required"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]


def test_method_not_allowed(client: TestClient) -> None:
    response = client.post("/api/health", headers={"X-DUT-CSRF": "1"})
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert "GET" in response.headers["allow"]


def test_internal_error_hides_details(client: TestClient) -> None:
    def broken_dependency() -> None:
        raise RuntimeError("private database connection details")

    app.dependency_overrides[get_db] = broken_dependency
    try:
        response = client.get("/api/health")
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
        assert "private" not in response.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "failure",
    [
        IntegrityError("private SQL", {}, ForeignKeyViolation("private FK")),
        StaleDataError("private stale row"),
    ],
)
def test_related_data_race_returns_conflict(client, failure):
    def broken_dependency():
        raise failure

    app.dependency_overrides[get_db] = broken_dependency
    try:
        response = client.get("/api/health")
        assert response.status_code == 409
        assert response.json()["error"] == {
            "code": "conflict",
            "message": "Dữ liệu liên quan vừa thay đổi. Vui lòng tải lại trang.",
            "request_id": response.headers["X-Request-ID"],
        }
        assert "private" not in response.text
    finally:
        app.dependency_overrides.clear()


def test_unhandled_unique_violation_keeps_internal_error(client):
    def broken_dependency():
        raise IntegrityError("private SQL", {}, UniqueViolation("private unique"))

    app.dependency_overrides[get_db] = broken_dependency
    try:
        response = client.get("/api/health")
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "failure",
    [
        IntegrityError("SQL", {}, ForeignKeyViolation()),
        StaleDataError("stale"),
    ],
)
def test_request_session_rolls_back_before_error_handler(monkeypatch, failure):
    from unittest.mock import MagicMock

    from app import db

    factory = MagicMock()
    session = factory.return_value.__enter__.return_value
    monkeypatch.setattr(db, "SessionLocal", factory)
    dependency = db.get_db()
    assert next(dependency) is session
    with pytest.raises(type(failure)):
        dependency.throw(failure)
    session.rollback.assert_called_once_with()
