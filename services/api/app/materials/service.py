import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.models import AuditEvent, User
from app.courses.locking import recheck_class_role
from app.deps import require_class_lecturer, require_class_member
from app.errors import APIError
from app.ingest import queue
from app.ingest.formats import EXTENSIONS, OFFICE, check_upload, material_kind, soffice_path
from app.materials.models import Material, MaterialKind, MaterialVersion
from app.materials.schemas import LecturerMaterial, UploadResult, VersionDetail
from app.materials.storage import Storage


class UploadSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DUT_", extra="ignore")
    max_upload_bytes: int = Field(default=50 * 1024 * 1024, gt=0)


@dataclass(frozen=True)
class ValidatedFile:
    filename: str
    extension: str
    kind: MaterialKind
    data: bytes
    checksum: str


def validate_file(upload: UploadFile) -> ValidatedFile:
    filename = upload.filename or ""
    if (
        not filename
        or any(char in filename for char in ("/", "\\", ":"))
        or any(ord(char) < 32 or ord(char) == 127 for char in filename)
    ):
        raise APIError(422, "invalid_filename", "Tên tệp không hợp lệ.")
    extension = PurePosixPath(filename).suffix.lower().lstrip(".")
    if extension not in EXTENSIONS:
        raise APIError(
            415,
            "unsupported_media_type",
            "Chỉ hỗ trợ PDF, PowerPoint, Word, TXT, MD, notebook và tệp mã nguồn.",
        )
    if extension in OFFICE and soffice_path() is None:
        raise APIError(
            503,
            "office_converter_unavailable",
            "Máy chủ chưa cài bộ chuyển đổi PowerPoint/Word. Hãy lưu tệp thành PDF rồi tải lên.",
        )
    limit = UploadSettings().max_upload_bytes
    data = bytearray()
    while block := upload.file.read(min(64 * 1024, limit + 1 - len(data))):
        data.extend(block)
        if len(data) > limit:
            raise APIError(413, "file_too_large", "Tệp vượt quá dung lượng cho phép.")
    if problem := check_upload(extension, bytes(data)):
        raise APIError(415, "unsupported_media_type", problem)
    return ValidatedFile(
        filename,
        extension,
        material_kind(extension),
        bytes(data),
        hashlib.sha256(data).hexdigest(),
    )


def lecturer_material(db: Session, user: User, material_id: UUID) -> Material:
    material = db.get(Material, material_id)
    if material is None:
        raise HTTPException(404)
    classroom = require_class_member(material.class_id, db, user)
    require_class_lecturer(classroom, db, user)
    return material


def material_view(
    db: Session, material: Material, versions: list[MaterialVersion] | None = None
) -> LecturerMaterial:
    if versions is None:
        versions = list(
            db.scalars(select(MaterialVersion).where(MaterialVersion.material_id == material.id))
        )
    item = LecturerMaterial.model_validate(material)
    item.has_published_versions = any(v.published_at is not None for v in versions)
    return item


def save_upload(
    db: Session,
    user: User,
    material: Material,
    file: ValidatedFile,
    storage: Storage,
    *,
    new_material: bool,
) -> UploadResult:
    if new_material:
        recheck_class_role(db, user, material.class_id)
        material.id = uuid4()
        db.add(material)
        db.flush()
        number = 1
    else:
        # Serialize version allocation on the parent, including when there are no versions.
        from app.materials.publication import lock_material

        material = lock_material(db, user, material.id)
        number = (
            db.scalar(
                select(func.max(MaterialVersion.version_no)).where(
                    MaterialVersion.material_id == material.id
                )
            )
            or 0
        ) + 1
    version_id = uuid4()
    key = f"materials/{material.id}/{version_id}.{file.extension}"
    version = MaterialVersion(
        id=version_id,
        material_id=material.id,
        version_no=number,
        status="uploaded",
        storage_key=key,
        checksum_sha256=file.checksum,
        original_filename=file.filename,
        size_bytes=len(file.data),
        created_by=user.id,
    )
    try:
        storage.put(key, file.data)
        db.add(version)
        if new_material:
            db.add(
                AuditEvent(
                    actor_id=user.id,
                    action="material.create",
                    target_type="material",
                    target_id=material.id,
                    detail={},
                )
            )
        db.add(
            AuditEvent(
                actor_id=user.id,
                action="material_version.create",
                target_type="material_version",
                target_id=version_id,
                detail={},
            )
        )
        db.flush()
        result = UploadResult(
            material=material_view(db, material),
            version=VersionDetail.model_validate(version),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    queue.enqueue_ingest(version_id)
    return result
