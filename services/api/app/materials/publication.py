"""Publication changes serialize on the material and commit with the class epoch."""

import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import AuditEvent, User
from app.courses.locking import recheck_class_role
from app.courses.models import Class, Lesson
from app.errors import APIError
from app.materials.models import Chunk, Material, MaterialVersion
from app.materials.schemas import LecturerMaterial, MaterialUpdate, VersionDetail
from app.materials.service import lecturer_material, material_view
from app.materials.storage import Storage
from app.notifications.service import notify_class_students
from app.practice.models import PracticeQuestion
from app.progress.models import ReadingPosition
from app.tutor.models import ChatSession, Citation

logger = logging.getLogger(__name__)


def lock_material(db: Session, user: User, material_id: UUID) -> Material:
    lecturer_material(db, user, material_id)
    material = db.scalar(
        select(Material)
        .where(Material.id == material_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if material is None:
        raise HTTPException(404)
    recheck_class_role(db, user, material.class_id)
    return material


def lock_publication_class(db: Session, user: User, material_id: UUID) -> None:
    initial = lecturer_material(db, user, material_id)
    # Only epoch writers need this lock. Take it before the material so an ask
    # holding class SHARE cannot deadlock against a writer holding the material.
    # NO KEY UPDATE conflicts with tutor SHARE, while allowing child FK inserts
    # (KEY SHARE) from a generation already holding a source material lock.
    db.execute(select(Class.id).where(Class.id == initial.class_id).with_for_update(key_share=True))


def delete_material(db: Session, user: User, material_id: UUID, storage: Storage) -> None:
    material = lock_material(db, user, material_id)
    versions = list(
        db.scalars(
            select(MaterialVersion)
            .where(MaterialVersion.material_id == material.id)
            .order_by(MaterialVersion.version_no)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    error = APIError(
        409,
        "material_in_use",
        "Học liệu đang được sử dụng hoặc đã từng công bố. Hãy thu hồi thay vì xóa.",
    )
    if any(v.published_at is not None for v in versions):
        raise error
    if any(v.status == "processing" for v in versions):
        raise APIError(
            409,
            "material_in_use",
            "Học liệu đang được xử lý. Vui lòng chờ xử lý xong rồi thử xóa lại.",
        )
    version_ids = [v.id for v in versions]
    chunks = select(Chunk.id).where(Chunk.version_id.in_(version_ids))
    references = (
        select(ChatSession.id).where(ChatSession.material_id == material.id),
        select(Citation.id).where(
            or_(Citation.version_id.in_(version_ids), Citation.chunk_id.in_(chunks))
        ),
        select(PracticeQuestion.id).where(
            or_(
                PracticeQuestion.source_version_id.in_(version_ids),
                PracticeQuestion.source_chunk_id.in_(chunks),
            )
        ),
    )
    if any(db.scalar(query.limit(1)) is not None for query in references):
        raise error
    keys = [v.storage_key for v in versions]
    try:
        db.execute(
            delete(ReadingPosition).where(
                or_(
                    ReadingPosition.material_id == material.id,
                    ReadingPosition.version_id.in_(version_ids),
                )
            )
        )
        material.active_version_id = None
        db.flush()
        db.execute(delete(MaterialVersion).where(MaterialVersion.material_id == material.id))
        audit(db, user, "material.delete", material.id, "material")
        db.delete(material)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise error from None
    # The database is authoritative. Failed file cleanup must never undo a committed deletion.
    for key in keys:
        try:
            storage.delete(key)
        except Exception:
            logger.warning(
                "Material file cleanup failed material=%s code=storage_delete_failed", material_id
            )


def bump_content(db: Session, material: Material) -> None:
    db.execute(
        update(Class)
        .where(Class.id == material.class_id)
        .values(content_version=Class.content_version + 1)
    )


def audit(db: Session, user: User, action: str, target_id: UUID, target_type: str) -> None:
    db.add(
        AuditEvent(
            actor_id=user.id, action=action, target_type=target_type, target_id=target_id, detail={}
        )
    )


def change_publication(
    db: Session, user: User, version: MaterialVersion, *, publish: bool
) -> VersionDetail:
    lock_publication_class(db, user, version.material_id)
    material = lock_material(db, user, version.material_id)
    # A concurrent publisher may have changed this identity while we waited for the lock.
    locked = db.scalar(
        select(MaterialVersion)
        .where(MaterialVersion.id == version.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if locked is None:
        raise HTTPException(404)
    version = locked
    allowed = {"ready"} if publish else {"published", "ready", "superseded"}
    if version.status not in allowed:
        raise APIError(409, "invalid_state", "Trạng thái học liệu không cho phép thao tác này.")
    now = datetime.now(UTC)
    if publish:
        db.execute(
            update(MaterialVersion)
            .where(
                MaterialVersion.material_id == material.id, MaterialVersion.status == "published"
            )
            .values(status="superseded")
        )
        changed = db.scalar(
            update(MaterialVersion)
            .where(MaterialVersion.id == version.id, MaterialVersion.status == "ready")
            .values(status="published", published_at=now, published_by=user.id)
            .returning(MaterialVersion.id)
        )
        if changed is None:
            db.rollback()
            raise APIError(409, "invalid_state", "Chỉ công bố học liệu đã sẵn sàng.")
        replaced = material.active_version_id is not None
        material.active_version_id = version.id
        bump_content(db, material)
        if material.visibility == "students":
            notify_class_students(
                db,
                material.class_id,
                "material_published",
                "material",
                material.id,
                f"{'Học liệu đã cập nhật' if replaced else 'Học liệu mới'}: {material.title}",
                actor_id=user.id,
            )
    else:
        version.status = "revoked"
        version.revoked_at = now
        version.revoked_by = user.id
        if material.active_version_id == version.id:
            material.active_version_id = None
            bump_content(db, material)
    audit(
        db,
        user,
        "material_version.publish" if publish else "material_version.revoke",
        version.id,
        "material_version",
    )
    db.flush()
    db.refresh(version)
    result = VersionDetail.model_validate(version)
    db.commit()
    return result


def patch_material(
    db: Session, user: User, material_id: UUID, data: MaterialUpdate
) -> LecturerMaterial:
    if "visibility" in data.model_fields_set:
        lock_publication_class(db, user, material_id)
    material = lock_material(db, user, material_id)
    if "lesson_id" in data.model_fields_set and data.lesson_id is not None:
        lesson = db.get(Lesson, data.lesson_id)
        if lesson is None or lesson.class_id != material.class_id:
            raise HTTPException(404)
    if "visibility" in data.model_fields_set and data.visibility != material.visibility:
        bump_content(db, material)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(material, key, value)
    audit(db, user, "material.update", material.id, "material")
    db.flush()
    db.refresh(material)
    result = material_view(db, material)
    db.commit()
    return result
