import runpy
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import main


@pytest.mark.parametrize("path", ["/", "/assets/test.txt", "/api/auth/me", "/api/not-found"])
def test_hosted_security_headers(monkeypatch, tmp_path, path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "test.txt").write_text("static", encoding="utf-8")
    (tmp_path / "index.html").write_text("<html>demo</html>", encoding="utf-8")
    monkeypatch.setenv("DUT_WEB_DIR", str(tmp_path))
    hosted = FastAPI()
    hosted.router.routes = list(main.app.router.routes)
    hosted.user_middleware = list(main.app.user_middleware)
    monkeypatch.setattr(main, "app", hosted)
    module = runpy.run_path(str(Path(__file__).resolve().parents[3] / "deploy/hf-space/serve.py"))
    assert module["app"] is hosted
    response = TestClient(hosted).get(path)
    assert response.status_code == (
        401 if path == "/api/auth/me" else 404 if path == "/api/not-found" else 200
    )
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "same-origin"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert (
        response.headers["Content-Security-Policy"]
        == "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
    )
    assert "Strict-Transport-Security" not in response.headers
