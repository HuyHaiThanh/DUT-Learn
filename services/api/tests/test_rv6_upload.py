import asyncio
from unittest.mock import Mock
from uuid import uuid4

import pytest
from starlette.formparsers import MultiPartParser

from app.db import get_db
from app.main import app


@pytest.mark.parametrize("route", ["classes/{}/materials", "materials/{}/versions"])
@pytest.mark.parametrize("case", ["anonymous", "length", "chunked", "csrf"])
def test_upload_gate_before_parser(monkeypatch, route, case):
    from app import deps

    monkeypatch.setenv("DUT_MAX_UPLOAD_BYTES", "16")
    monkeypatch.setattr(deps, "get_current_session", lambda request, db: Mock(user_id=uuid4()))
    monkeypatch.setattr(deps, "get_current_user", lambda session, db: Mock(is_active=True))
    app.dependency_overrides[get_db] = lambda: iter([Mock()])
    reads = []
    parsed = []
    original = MultiPartParser.parse

    async def parse(self):
        parsed.append(True)
        return await original(self)

    monkeypatch.setattr(MultiPartParser, "parse", parse)
    headers = [(b"content-type", b"multipart/form-data; boundary=test")]
    if case != "csrf":
        headers.append((b"x-dut-csrf", b"1"))
    if case != "anonymous":
        headers.append((b"cookie", b"dut_session=test"))
    if case == "length":
        headers.append((b"content-length", b"2000000"))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/" + route.format(uuid4()),
        "query_string": b"",
        "headers": headers,
        "server": ("test", 80),
        "client": ("test", 123),
    }
    messages = []

    async def receive():
        reads.append(True)
        if len(reads) > 1:
            return {"type": "http.disconnect"}
        return {"type": "http.request", "body": b"x" * 1100000, "more_body": False}

    async def send(message):
        messages.append(message)

    try:
        asyncio.run(app(scope, receive, send))
    finally:
        app.dependency_overrides.clear()
    start = next(m for m in messages if m["type"] == "http.response.start")
    expected = {"anonymous": 401, "length": 413, "chunked": 413, "csrf": 403}[case]
    assert start["status"] == expected
    if case != "chunked":
        assert not parsed
        assert not reads


@pytest.mark.parametrize("route", ["classes/{}/materials", "materials/{}/versions"])
@pytest.mark.parametrize("variant", ["bad_id", "root_path"])
def test_upload_gate_covers_bad_ids_and_root_path(monkeypatch, route, variant):
    parsed = []
    original = MultiPartParser.parse

    async def parse(self):
        parsed.append(True)
        return await original(self)

    monkeypatch.setattr(MultiPartParser, "parse", parse)
    target = route.format("not-a-uuid" if variant == "bad_id" else uuid4())
    root = "/prefix" if variant == "root_path" else ""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "root_path": root,
        "path": f"{root}/api/{target}",
        "query_string": b"",
        "headers": [
            (b"content-type", b"multipart/form-data; boundary=test"),
            (b"x-dut-csrf", b"1"),
            (b"content-length", b"2000000"),
        ],
        "server": ("test", 80),
        "client": ("test", 123),
    }
    messages, reads = [], []

    async def receive():
        reads.append(True)
        return {"type": "http.request", "body": b"x" * 2000000, "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    assert start["status"] == 401
    assert not parsed
    assert not reads
