from collections import OrderedDict
from collections.abc import Iterator
from pathlib import PurePosixPath
from threading import Lock
from typing import Annotated, BinaryIO
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from pymupdf import FileDataError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.locking import recheck_class_role
from app.courses.models import Class, Lesson
from app.db import get_db
from app.deps import class_role, require_class_lecturer, require_class_member, require_user
from app.errors import APIError
from app.ingest import queue
from app.ingest.extract import Document
from app.ingest.formats import OFFICE, extract_document, source_format
from app.materials.models import Chunk, Material, MaterialVersion, Visibility
from app.materials.policy import can_read_version
from app.materials.publication import (
    change_publication,
    delete_material,
    lock_material,
    lock_publication_class,
    patch_material,
)
from app.materials.schemas import (
    LecturerMaterial,
    MaterialUpdate,
    Outline,
    OutlineItem,
    PageChunk,
    PageText,
    StudentMaterial,
    UploadResult,
    VersionDetail,
    VersionSummary,
)
from app.materials.service import lecturer_material, material_view, save_upload, validate_file
from app.materials.storage import LocalStorage, Storage
from app.progress.models import LearningEvent, ReadingPosition

router = APIRouter(prefix="/api", tags=["materials"])

# Uploaded versions are immutable (keyed by id + checksum), so the canonical extraction can be
# reused across page turns. Permission is still checked on every request before this is used.
_DOCUMENT_CACHE: OrderedDict[tuple[UUID, str], Document] = OrderedDict()
_DOCUMENT_CACHE_SIZE = 4
_DOCUMENT_CACHE_LOCK = Lock()


def get_storage() -> Storage:
    return LocalStorage()


def canonical_document(version: MaterialVersion, kind: str, storage: Storage) -> Document:
    key = (version.id, version.checksum_sha256)
    with _DOCUMENT_CACHE_LOCK:
        cached = _DOCUMENT_CACHE.get(key)
        if cached is not None:
            _DOCUMENT_CACHE.move_to_end(key)
            return cached
    with storage.open(version.storage_key) as stream:
        data = stream.read()
    # Reuse T09 canonical extraction, including NFC, restored spaces and footer removal.
    # Joining chunks loses gaps/overlaps and cannot reproduce offsets reliably.
    document = extract_document(data, PurePosixPath(version.storage_key).suffix.lower()[1:])
    with _DOCUMENT_CACHE_LOCK:
        _DOCUMENT_CACHE[key] = document
        _DOCUMENT_CACHE.move_to_end(key)
        while len(_DOCUMENT_CACHE) > _DOCUMENT_CACHE_SIZE:
            _DOCUMENT_CACHE.popitem(last=False)
    return document


@router.post("/classes/{class_id}/materials", status_code=201)
def create_material(
    file: UploadFile,
    title: Annotated[str, Form(min_length=1, max_length=200)],
    classroom: Class = Depends(require_class_lecturer),
    lesson_id: Annotated[UUID | None, Form()] = None,
    visibility: Annotated[Visibility, Form()] = "students",
    source_note: Annotated[str | None, Form()] = None,
    license_note: Annotated[str | None, Form()] = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
    storage: Storage = Depends(get_storage),
) -> UploadResult:
    if not title.strip():
        raise APIError(422, "validation_error", "Tiêu đề không được để trống.")
    if lesson_id is not None:
        lesson = db.get(Lesson, lesson_id)
        if lesson is None or lesson.class_id != classroom.id:
            raise HTTPException(404)
    validated = validate_file(file)
    material = Material(
        class_id=classroom.id,
        lesson_id=lesson_id,
        title=title.strip(),
        kind=validated.kind,
        visibility=visibility,
        source_note=source_note,
        license_note=license_note,
    )
    return save_upload(db, user, material, validated, storage, new_material=True)


@router.post("/materials/{material_id}/versions", status_code=201)
def create_version(
    material_id: UUID,
    file: UploadFile,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
    storage: Storage = Depends(get_storage),
) -> UploadResult:
    material = lecturer_material(db, user, material_id)
    validated = validate_file(file)
    if validated.kind != material.kind:
        raise APIError(422, "material_kind_mismatch", "Loại tệp phải trùng với học liệu.")
    return save_upload(db, user, material, validated, storage, new_material=False)


@router.get("/classes/{class_id}/materials")
def list_materials(
    classroom: Class = Depends(require_class_member),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> list[LecturerMaterial] | list[StudentMaterial]:
    if class_role(db, user, classroom.id) == "lecturer":
        materials = list(
            db.scalars(
                select(Material)
                .where(Material.class_id == classroom.id)
                .order_by(Material.created_at, Material.id)
            )
        )
        by_material: dict[UUID, list[MaterialVersion]] = {}
        for version in db.scalars(
            select(MaterialVersion)
            .where(MaterialVersion.material_id.in_([m.id for m in materials]))
            .order_by(MaterialVersion.version_no)
        ):
            by_material.setdefault(version.material_id, []).append(version)
        result = []
        for material in materials:
            versions = by_material.get(material.id, [])
            item = material_view(db, material, versions)
            item.versions = [VersionSummary.model_validate(version) for version in versions]
            active = next((v for v in versions if v.id == material.active_version_id), None)
            item.page_count = active.page_count if active is not None else None
            latest = versions[-1] if versions else None
            shown = active or latest
            item.source_format = source_format(shown.original_filename if shown else None)
            item.published_at = active.published_at if active is not None else None
            if latest is not None and latest.quality_report is not None:
                report = latest.quality_report
                item.quality_report = {
                    key: report.get(key)
                    for key in (
                        "page_count",
                        "chunk_count",
                        "glued_tokens_before",
                        "glued_tokens_after",
                    )
                }
                item.quality_report["empty_pages"] = len(report.get("empty_pages", []))
            result.append(item)
        return result
    rows = db.execute(
        select(Material, MaterialVersion)
        .join(
            MaterialVersion,
            (MaterialVersion.id == Material.active_version_id)
            & (MaterialVersion.material_id == Material.id),
        )
        .where(
            Material.class_id == classroom.id,
            Material.visibility == "students",
            MaterialVersion.status == "published",
        )
        .order_by(Material.created_at, Material.id)
    ).all()
    ids = [material.id for material, _ in rows]
    opened = set(
        db.scalars(
            select(LearningEvent.ref_id).where(
                LearningEvent.user_id == user.id,
                LearningEvent.type == "material_opened",
                LearningEvent.ref_id.in_(ids),
            )
        )
    )
    # Only a position in the version still in force counts (as /me/continue).
    positions = {
        material_id: page
        for material_id, version_id, page in db.execute(
            select(
                ReadingPosition.material_id, ReadingPosition.version_id, ReadingPosition.page_index
            ).where(ReadingPosition.user_id == user.id, ReadingPosition.material_id.in_(ids))
        )
        if any(m.id == material_id and m.active_version_id == version_id for m, _ in rows)
    }
    return [
        StudentMaterial(
            id=material.id,
            title=material.title,
            lesson_id=material.lesson_id,
            kind=material.kind,
            active_version_id=material.active_version_id,
            page_count=version.page_count,
            source_note=material.source_note,
            license_note=material.license_note,
            source_format=source_format(version.original_filename),
            published_at=version.published_at,
            opened=material.id in opened,
            last_page=positions.get(material.id),
        )
        for material, version in rows
    ]


def find_version(db: Session, version_id: UUID) -> MaterialVersion:
    version = db.get(MaterialVersion, version_id)
    if version is None:
        raise HTTPException(404)
    return version


@router.post("/material-versions/{version_id}/publish")
def publish_version(
    version_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> VersionDetail:
    return change_publication(db, user, find_version(db, version_id), publish=True)


@router.post("/material-versions/{version_id}/revoke")
def revoke_version(
    version_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> VersionDetail:
    return change_publication(db, user, find_version(db, version_id), publish=False)


@router.patch("/materials/{material_id}")
def update_material(
    material_id: UUID,
    data: MaterialUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> LecturerMaterial:
    return patch_material(db, user, material_id, data)


@router.delete("/materials/{material_id}", status_code=204)
def remove_material(
    material_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
    storage: Storage = Depends(get_storage),
) -> Response:
    delete_material(db, user, material_id, storage)
    return Response(status_code=204)


def readable_document(
    db: Session, user: User, version_id: UUID, storage: Storage
) -> tuple[MaterialVersion, Material, Document]:
    """The canonical text of a version the user may read (I1), for the reader endpoints."""
    version = find_version(db, version_id)
    if not can_read_version(db, user, version):
        raise HTTPException(404)
    if version.status == "failed":
        raise APIError(409, "invalid_state", "Học liệu này xử lý lỗi, không đọc được.")
    material = db.get(Material, version.material_id)
    assert material is not None
    try:
        document = canonical_document(version, material.kind, storage)
    except FileNotFoundError:
        raise HTTPException(404) from None
    except (ValueError, FileDataError):
        raise APIError(409, "invalid_state", "Học liệu này xử lý lỗi, không đọc được.") from None
    return version, material, document


@router.get("/material-versions/{version_id}/outline")
def outline(
    version_id: UUID,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
    storage: Storage = Depends(get_storage),
) -> Outline:
    _, _, document = readable_document(db, user, version_id, storage)
    entries = document.outline
    last = len(document.pages) - 1
    items = []
    for i, entry in enumerate(entries):
        following = next((e for e in entries[i + 1 :] if e.level <= entry.level), None)
        end = last if following is None else max(entry.page_index, following.page_index - 1)
        items.append(
            OutlineItem(
                level=entry.level, title=entry.title, page_index=entry.page_index, page_end=end
            )
        )
    response.headers["Cache-Control"] = "private, no-store"
    return Outline(entries=items)


@router.get("/material-versions/{version_id}/pages/{page}/text")
def page_text(
    version_id: UUID,
    page: int,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
    storage: Storage = Depends(get_storage),
) -> PageText:
    if page < 0:
        raise HTTPException(404)  # Same answer as a version the user cannot read.
    version, material, document = readable_document(db, user, version_id, storage)
    if page >= len(document.pages):
        raise HTTPException(404)
    current = document.pages[page]
    chunks = db.scalars(
        select(Chunk)
        .where(Chunk.version_id == version.id, Chunk.page_index == page)
        .order_by(Chunk.ordinal)
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Page-Count"] = str(len(document.pages))
    response.headers["X-Material-Kind"] = material.kind
    return PageText(
        page_index=page,
        page_label=current.label,
        text=current.text,
        chunks=[PageChunk.model_validate(chunk) for chunk in chunks],
    )


@router.get("/material-versions/{version_id}")
def version_status(
    version_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> VersionDetail:
    version = find_version(db, version_id)
    lecturer_material(db, user, version.material_id)
    return VersionDetail.model_validate(version)


@router.post("/material-versions/{version_id}/reprocess")
def reprocess_version(
    version_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> VersionDetail:
    version = find_version(db, version_id)
    lock_publication_class(db, user, version.material_id)
    material = lock_material(db, user, version.material_id)
    db.execute(select(MaterialVersion.id).where(MaterialVersion.id == version_id).with_for_update())
    recheck_class_role(db, user, material.class_id)
    changed = db.scalar(
        update(MaterialVersion)
        .where(MaterialVersion.id == version_id, MaterialVersion.status == "failed")
        .values(status="uploaded", error=None, processing_started_at=None)
        .returning(MaterialVersion.id)
    )
    if changed is None:
        db.rollback()
        raise APIError(409, "invalid_state", "Chỉ có thể xử lý lại học liệu bị lỗi.")
    db.refresh(version)
    result = VersionDetail.model_validate(version)
    db.commit()
    queue.enqueue_ingest(version_id)
    return result


def stream_file(stream: BinaryIO) -> Iterator[bytes]:
    with stream:
        while block := stream.read(64 * 1024):
            yield block


@router.get("/material-versions/{version_id}/file")
def read_file(
    version_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
    storage: Storage = Depends(get_storage),
) -> StreamingResponse:
    version = find_version(db, version_id)
    if not can_read_version(db, user, version):
        raise HTTPException(404)
    try:
        stream = storage.open(version.storage_key)
    except FileNotFoundError:
        raise HTTPException(404) from None
    extension = PurePosixPath(version.storage_key).suffix
    # RV87: code and notebooks are served as plain text; an Office upload not yet
    # converted is served as a download, never rendered.
    media_type = {".pdf": "application/pdf", ".md": "text/markdown"}.get(
        extension,
        "application/octet-stream" if extension[1:] in OFFICE else "text/plain; charset=utf-8",
    )
    filename = (version.original_filename or f"material{extension}").replace("\\", "/")
    filename = filename.rsplit("/", 1)[-1]
    if PurePosixPath(filename).suffix.lower() != extension:
        filename = str(PurePosixPath(filename).with_suffix(extension))  # e.g. OOP3.pptx → .pdf
    filename = "".join(char for char in filename if ord(char) >= 32 and ord(char) != 127)
    return StreamingResponse(
        stream_file(stream),
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(filename, safe='')}",
        },
    )
