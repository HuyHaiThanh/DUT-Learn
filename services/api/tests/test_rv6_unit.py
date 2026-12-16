"""RV6 regressions with fake database and hasher; no PostgreSQL required."""

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, BoundedSemaphore, Event, Lock
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from app import demo_seed
from app.admin.schemas import UserCreate
from app.auth import security, service
from app.auth.schemas import LoginInput, PasswordChange, PasswordInput
from app.config import get_settings
from app.errors import APIError, http_error


@pytest.mark.parametrize("value", ["x", "x" * 9, " " * 10, "x" * 1025])
@pytest.mark.parametrize("kind", ["create", "reset", "change"])
def test_new_password_policy(kind, value):
    schema, payload = {
        "create": (UserCreate, {"email": "a@example.test", "full_name": "Test", "password": value}),
        "reset": (PasswordInput, {"password": value}),
        "change": (PasswordChange, {"current_password": "x", "new_password": value}),
    }[kind]
    with pytest.raises(ValidationError):
        schema.model_validate(payload)


def test_login_keeps_legacy_password_and_new_password_boundaries():
    assert LoginInput(email="a", password="x").password == "x"
    for password in ["x" * 10, "x" * 1024]:
        assert PasswordInput(password=password).password == password


@pytest.mark.parametrize(
    "missing", ["DUT_DEMO_ADMIN_PASSWORD", "DUT_DEMO_LECTURER_PASSWORD", "DUT_DEMO_PASSWORD"]
)
def test_demo_missing_role_password_before_database(monkeypatch, missing):
    for index, name in enumerate(
        ["DUT_DEMO_ADMIN_PASSWORD", "DUT_DEMO_LECTURER_PASSWORD", "DUT_DEMO_PASSWORD"]
    ):
        monkeypatch.setenv(name, f"password-{index}-long")
    monkeypatch.delenv(missing)
    db = Mock()
    with pytest.raises(ValueError, match=missing):
        demo_seed.seed(db)
    assert not db.mock_calls
    factory = Mock(side_effect=AssertionError("Database must not be opened"))
    monkeypatch.setattr(demo_seed, "SessionLocal", factory)
    monkeypatch.setattr(sys, "argv", ["app.demo_seed"])
    with pytest.raises(SystemExit) as error:
        demo_seed.main()
    assert error.value.code == 1
    factory.assert_not_called()


@pytest.mark.parametrize("pair", [(0, 1), (0, 2), (1, 2)])
def test_demo_duplicate_role_password_before_database(monkeypatch, pair):
    names = ["DUT_DEMO_ADMIN_PASSWORD", "DUT_DEMO_LECTURER_PASSWORD", "DUT_DEMO_PASSWORD"]
    for index, name in enumerate(names):
        monkeypatch.setenv(name, f"password-{index}-long")
    for index in pair:
        monkeypatch.setenv(names[index], "duplicate-password")
    db = Mock()
    with pytest.raises(ValueError, match="khác nhau"):
        demo_seed.seed(db)
    assert not db.mock_calls
    factory = Mock(side_effect=AssertionError("Database must not be opened"))
    monkeypatch.setattr(demo_seed, "SessionLocal", factory)
    monkeypatch.setattr(sys, "argv", ["app.demo_seed"])
    with pytest.raises(SystemExit) as error:
        demo_seed.main()
    assert error.value.code == 1
    factory.assert_not_called()


def test_password_slots_login_busy_then_recovers(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "password_hash_concurrency", 2)
    monkeypatch.setattr(settings, "password_hash_wait_s", 0.02)
    monkeypatch.setattr(security, "_password_slots", BoundedSemaphore(2), raising=False)
    entered = Barrier(3)
    release = Event()

    calls = 0
    lock = Lock()

    def blocking_verify(encoded, password):
        nonlocal calls
        with lock:
            calls += 1
            number = calls
        if number <= 2:
            entered.wait(timeout=3)
            assert release.wait(timeout=3)
        return True

    monkeypatch.setattr(security, "password_hasher", Mock(verify=blocking_verify))
    monkeypatch.setattr(service, "lock_credentials", lambda *args: None)
    monkeypatch.setattr(service, "check_attempts", lambda *args: (datetime.now(UTC), 0))
    user = SimpleNamespace(id=uuid4(), password_hash="fake", is_active=True)
    db = Mock()
    db.scalar.return_value = user
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(security.verify_password, "password", "fake") for _ in range(2)
            ]
            try:
                entered.wait(timeout=3)
                api = FastAPI()
                api.add_exception_handler(HTTPException, http_error)

                @api.post("/login")
                def login(request: Request):
                    request.state.request_id = "rv6"
                    service.login(db, "test@example.test", "password", None)

                response = TestClient(api).post("/login")
                assert response.status_code == 429
                assert response.json()["error"]["code"] == "auth_busy"
                assert int(response.headers["Retry-After"]) >= 1
                db.add.assert_not_called()
                db.commit.assert_not_called()
                with pytest.raises(APIError):
                    security.hash_password("new-password")
            finally:
                release.set()
            assert all(f.result(timeout=3) for f in futures)
        monkeypatch.setattr(security.password_hasher, "verify", lambda *args: True)
        assert service.login(db, "test@example.test", "password", None)[0] is user
        assert db.commit.call_count == 1
    finally:
        release.set()


def test_change_password_rotates_hash_preserves_expiry(monkeypatch):
    db = Mock()
    user = SimpleNamespace(
        id=uuid4(), email="test@example.test", is_active=True, password_hash="old"
    )
    expires = datetime.now(UTC) + timedelta(hours=1)
    session = SimpleNamespace(id=uuid4(), revoked_at=None, expires_at=expires, token_hash="old")
    monkeypatch.setattr(service, "lock_credentials", lambda *args: None)
    monkeypatch.setattr(service, "check_attempts", lambda *args: (datetime.now(UTC), 0))
    monkeypatch.setattr(service, "verify_password", lambda *args: True)
    monkeypatch.setattr(service, "hash_password", lambda *args: "new-hash")
    revoke = Mock()
    monkeypatch.setattr(service, "revoke_sessions", revoke)
    token = service.change_password(db, user, session, "old", "new-password")
    assert token and session.token_hash == security.token_hash(token)
    assert session.token_hash != "old"
    assert session.expires_at == expires
    revoke.assert_called_once_with(db, user.id, session.id)
    db.commit.assert_called_once()


@pytest.mark.parametrize("kind", ["create", "reset", "change"])
@pytest.mark.parametrize("password", ["short", " " * 10])
def test_password_policy_http_422(kind, password):
    from app.db import get_db
    from app.deps import get_current_session, get_current_user, require_admin
    from app.main import app

    user = Mock()
    app.dependency_overrides[get_db] = lambda: Mock()
    app.dependency_overrides[require_admin] = lambda: user
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_current_session] = lambda: Mock()
    path, payload = {
        "create": (
            "/api/admin/users",
            {"email": "a@example.test", "full_name": "Test", "password": password},
        ),
        "reset": (f"/api/admin/users/{uuid4()}/password", {"password": password}),
        "change": ("/api/auth/password", {"current_password": "old", "new_password": password}),
    }[kind]
    try:
        response = TestClient(app).post(path, headers={"X-DUT-CSRF": "1"}, json=payload)
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Dữ liệu yêu cầu không hợp lệ."
