"""Authenticate upload requests before multipart parsing and bound streamed bodies."""

import re

from fastapi import HTTPException, Request
from starlette._utils import get_route_path
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import deps
from app.db import get_db
from app.errors import error_response, http_error
from app.materials.service import UploadSettings

UPLOAD_PATH = re.compile(
    r"/api/(?:classes/([^/]+)/materials|materials/([^/]+)/versions"
    r"|assignments/([^/]+)/(?:submissions|files)"
    r"|admin/classes/([^/]+)/members/import)/?$"
)


class UploadGate:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Match the path the router sees (root_path stripped). Any id shape is gated:
        # FastAPI validates the UUID only after it has parsed the multipart body.
        if (
            scope["type"] != "http"
            or scope.get("method") != "POST"
            or UPLOAD_PATH.fullmatch(get_route_path(scope)) is None
        ):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        # request_context runs outside this middleware and preserves CSRF precedence.
        try:
            if not request.cookies.get("dut_session"):
                raise HTTPException(401)
            await run_in_threadpool(self.authenticate, request)
        except HTTPException as exc:
            response = await http_error(request, exc)
            await response(scope, receive, send)
            return
        limit = UploadSettings().max_upload_bytes + 1024 * 1024
        if "/members/import" in get_route_path(scope):
            # UX8 roster CSV: 1 MB file plus multipart overhead, refused before buffering.
            limit = 1024 * 1024 + 64 * 1024

        async def too_large() -> None:
            response = error_response(
                request, 413, "file_too_large", "Tệp vượt quá dung lượng cho phép."
            )
            await response(scope, receive, send)

        length = request.headers.get("content-length")
        if length is not None:
            try:
                if int(length) > limit:
                    await too_large()
                    return
            except ValueError:
                pass
        size = 0
        exceeded = False

        async def bounded_receive() -> Message:
            nonlocal size, exceeded
            message = await receive()
            if message["type"] == "http.request":
                size += len(message.get("body", b""))
                if size > limit:
                    exceeded = True
                    # Starlette closes temporary upload files for this exception.
                    raise MultiPartException("Upload body limit exceeded")
            return message

        async def bounded_send(message: Message) -> None:
            if exceeded:
                if message["type"] == "http.response.start":
                    await too_large()
                return
            await send(message)

        await self.app(scope, bounded_receive, bounded_send)

    @staticmethod
    def authenticate(request: Request) -> None:
        # Honor the same database factory as router dependencies (including test overrides).
        factory = request.app.dependency_overrides.get(get_db, get_db)
        sessions = factory()
        try:
            db = next(sessions)
            session = deps.get_current_session(request, db)
            deps.get_current_user(session, db)
        finally:
            close = getattr(sessions, "close", None)
            if close is not None:
                close()
