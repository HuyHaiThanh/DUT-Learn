"""UX6: files on assignments and submissions, and comments on a submission.

Files are stored like materials (``app.materials.storage``) but never chunked or retrieved by
the tutor. They are always served as attachments, never inline.
"""

import hashlib
import io
import re
import unicodedata
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.assignments.models import (
    AssignmentFile,
    SubmissionComment,
    SubmissionFile,
    SubmissionVersion,
)
from app.assignments.schemas import SubmissionCreate
from app.auth.models import User
from app.errors import APIError
from app.materials.storage import Storage

MAX_FILES = 5
MAX_FILE_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = frozenset(
    "c h cpp cc hpp java py js ts cs sql go kt php ipynb txt md pdf zip".split()
)
_UNSAFE = re.compile(r"[\x00-\x1f\x7f<>:\"/\\|?*]")


@dataclass(frozen=True)
class IncomingFile:
    filename: str
    data: bytes
    content_type: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclass(frozen=True)
class SubmissionInput:
    content: str
    idempotency_key: str
    files: list[IncomingFile]


def clean_filename(name: str) -> str:
    """Last path segment, NFC, no control or reserved characters, at most 120 characters."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = _UNSAFE.sub("_", unicodedata.normalize("NFC", base))
    # Control and format characters (e.g. U+202E right-to-left override) could disguise a name.
    base = "".join(c for c in base if unicodedata.category(c) not in {"Cc", "Cf"}).strip(" .")
    if not base:
        base = "tep"
    if len(base) > 120:
        stem, dot, ext = base.rpartition(".")
        base = f"{stem[: 119 - len(ext)]}.{ext}" if dot and len(ext) <= 10 else base[:120]
    return base


def extension(name: str) -> str:
    _, dot, ext = name.rpartition(".")
    return ext.lower() if dot else ""


def check_files(files: list[IncomingFile]) -> None:
    if len(files) > MAX_FILES:
        raise APIError(422, "too_many_files", f"Tối đa {MAX_FILES} tệp mỗi lần.")
    for file in files:
        if extension(file.filename) not in ALLOWED_EXTENSIONS:
            raise APIError(
                422,
                "file_type_not_allowed",
                f"Không nhận loại tệp của “{file.filename}”.",
                {"filename": file.filename},
            )
        if len(file.data) > MAX_FILE_BYTES:
            raise APIError(
                422,
                "file_too_big",
                f"“{file.filename}” lớn hơn 10 MB.",
                {"filename": file.filename},
            )


async def _read_upload(upload: UploadFile) -> IncomingFile:
    data = await upload.read(MAX_FILE_BYTES + 1)
    return IncomingFile(
        filename=clean_filename(upload.filename or ""),
        data=data,
        content_type=(upload.content_type or "application/octet-stream")[:100],
    )


async def _form(request: Request) -> Any:
    try:
        return await request.form(max_files=MAX_FILES + 1, max_fields=10)
    except StarletteHTTPException as exc:
        # Starlette refuses past max_files with a bare 400: give the documented code.
        if exc.status_code == 400 and "files" in str(exc.detail).lower():
            raise APIError(422, "too_many_files", f"Tối đa {MAX_FILES} tệp mỗi lần.") from exc
        raise


async def read_files(request: Request) -> list[IncomingFile]:
    form = await _form(request)
    uploads = [value for value in form.getlist("files") if isinstance(value, UploadFile)]
    if len(uploads) > MAX_FILES:
        raise APIError(422, "too_many_files", f"Tối đa {MAX_FILES} tệp mỗi lần.")
    files = [await _read_upload(upload) for upload in uploads]
    check_files(files)
    return files


async def submission_input(request: Request) -> SubmissionInput:
    """JSON ``{content, idempotency_key}`` as before, or multipart with ``files``."""
    kind = request.headers.get("content-type", "")
    if kind.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
        form = await _form(request)
        uploads = [value for value in form.getlist("files") if isinstance(value, UploadFile)]
        if len(uploads) > MAX_FILES:
            raise APIError(422, "too_many_files", f"Tối đa {MAX_FILES} tệp mỗi lần.")
        content = form.get("content")
        key = form.get("idempotency_key")
        files = [await _read_upload(upload) for upload in uploads]
        raw: dict[str, Any] = {
            "content": content if isinstance(content, str) else "",
            "idempotency_key": key if isinstance(key, str) else "",
        }
    else:
        try:
            raw = await request.json()
        except ValueError as exc:
            raise HTTPException(422) from exc
        if not isinstance(raw, dict):
            raise HTTPException(422)
        files = []
    try:
        body = SubmissionCreate.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(422, "Dữ liệu bài nộp không hợp lệ.") from exc
    check_files(files)
    if not body.content.strip() and not files:
        raise APIError(422, "empty_submission", "Hãy nhập bài làm hoặc đính kèm ít nhất một tệp.")
    return SubmissionInput(content=body.content, idempotency_key=body.idempotency_key, files=files)


def store(
    storage: Storage, prefix: str, files: list[IncomingFile]
) -> list[tuple[IncomingFile, str]]:
    """Write files first; the caller deletes them again if its transaction fails."""
    written: list[tuple[IncomingFile, str]] = []
    try:
        for file in files:
            key = f"{prefix}/{uuid4().hex}"
            storage.put(key, file.data)
            written.append((file, key))
    except Exception:
        discard(storage, [key for _, key in written])
        raise
    return written


def discard(storage: Storage, keys: list[str]) -> None:
    for key in keys:
        try:
            storage.delete(key)
        except (OSError, ValueError):
            pass


def file_data(file: AssignmentFile | SubmissionFile) -> dict[str, Any]:
    return {
        "id": file.id,
        "filename": file.filename,
        "size_bytes": file.size_bytes,
        "content_type": file.content_type,
    }


def assignment_files(db: Session, assignment_ids: list[UUID]) -> dict[UUID, list[AssignmentFile]]:
    result: dict[UUID, list[AssignmentFile]] = {}
    for file in db.scalars(
        select(AssignmentFile)
        .where(AssignmentFile.assignment_id.in_(assignment_ids))
        .order_by(AssignmentFile.created_at, AssignmentFile.filename, AssignmentFile.id)
    ):
        result.setdefault(file.assignment_id, []).append(file)
    return result


def submission_files(db: Session, version_ids: list[UUID]) -> dict[UUID, list[SubmissionFile]]:
    result: dict[UUID, list[SubmissionFile]] = {}
    for file in db.scalars(
        select(SubmissionFile)
        .where(SubmissionFile.submission_version_id.in_(version_ids))
        .order_by(SubmissionFile.created_at, SubmissionFile.filename, SubmissionFile.id)
    ):
        result.setdefault(file.submission_version_id, []).append(file)
    return result


def _disposition(filename: str) -> str:
    from urllib.parse import quote

    ascii_name = filename.encode("ascii", "ignore").decode() or "tep"
    ascii_name = ascii_name.replace('"', "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


SAFE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
    "Content-Security-Policy": "default-src 'none'; sandbox",
}


def download(storage: Storage, key: str, filename: str) -> StreamingResponse:
    def chunks() -> Iterator[bytes]:
        with storage.open(key) as stream:
            while block := stream.read(64 * 1024):
                yield block

    try:
        if not storage.exists(key):
            raise HTTPException(404)
    except ValueError as exc:
        raise HTTPException(404) from exc
    # Always application/octet-stream: never let the browser render a student's file.
    return StreamingResponse(
        chunks(),
        media_type="application/octet-stream",
        headers={"Content-Disposition": _disposition(filename), **SAFE_HEADERS},
    )


def archive(
    storage: Storage, version: SubmissionVersion, files: list[SubmissionFile], name: str
) -> StreamingResponse:
    buffer = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("noi-dung.md", version.content or "")
        used.add("noi-dung.md")
        for file in files:
            entry = file.filename
            n = 1
            while entry in used:
                n += 1
                stem, dot, ext = file.filename.rpartition(".")
                entry = f"{stem} ({n}).{ext}" if dot else f"{file.filename} ({n})"
            used.add(entry)
            try:
                present = storage.exists(file.storage_key)
            except ValueError:
                present = False
            if not present:
                raise HTTPException(404, "Một tệp của bài nộp không còn trên máy chủ.")
            with storage.open(file.storage_key) as stream:
                bundle.writestr(entry, stream.read())
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": _disposition(f"{name}.zip"), **SAFE_HEADERS},
    )


def comment_data(db: Session, comment: SubmissionComment, viewer: User) -> dict[str, Any]:
    name = db.scalar(select(User.full_name).where(User.id == comment.author_id)) or "Người dùng"
    return {
        "id": comment.id,
        "author_name": name,
        "mine": comment.author_id == viewer.id,
        "body": comment.body,
        "created_at": comment.created_at,
    }
