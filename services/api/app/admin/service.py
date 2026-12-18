from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.admin.schemas import ClassUpdate, CourseUpdate, MemberUpdate, UserUpdate
from app.assignments.models import Assignment
from app.auth.models import AuditEvent, User
from app.auth.security import hash_password
from app.auth.service import lock_credentials, revoke_sessions
from app.courses.locking import recheck_admin
from app.courses.models import Class, ClassMember, Course, Lesson
from app.errors import APIError
from app.materials.models import Material
from app.practice.models import PracticeQuestion
from app.progress.models import LearningEvent
from app.tutor.models import ChatSession

# A separate advisory key namespace from the email hash used by credential operations.
ADMIN_SET_LOCK = "SELECT pg_advisory_xact_lock(1146442830, 1)"


def audit_change(
    db: Session,
    actor: User,
    target_id: UUID,
    target_type: str,
    action: str,
    fields: list[str],
) -> None:
    db.add(
        AuditEvent(
            actor_id=actor.id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail={name: True for name in fields},
        )
    )


def commit_change(db: Session, code: str = "conflict", message: str | None = None) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise APIError(409, code, message or "Dữ liệu đã tồn tại hoặc đang được sử dụng.") from None


def update_user(db: Session, actor: User, user_id: UUID, data: UserUpdate) -> User:
    changes = data.model_dump(exclude_unset=True)
    expected_role = changes.pop("expected_system_role", None)
    db.execute(text(ADMIN_SET_LOCK))
    target = db.get(User, user_id, populate_existing=True)
    if target is None:
        raise HTTPException(404)
    if "is_active" in changes:
        lock_credentials(db, target.email)
        db.refresh(target)
    target = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if target is None:
        raise HTTPException(404)
    recheck_admin(db, actor)
    if expected_role is not None and target.system_role != expected_role:
        raise APIError(
            409,
            "stale_role",
            "Vai trò của người dùng này vừa được thay đổi. Hãy tải lại danh sách rồi sửa lại.",
        )
    loses_admin = changes.get("system_role", target.system_role) != "admin" or not changes.get(
        "is_active", target.is_active
    )
    if target.id == actor.id and loses_admin:
        raise APIError(409, "self_lockout", "Bạn không thể tự hạ vai trò hoặc tự khóa tài khoản.")
    if target.system_role == "admin" and target.is_active and loses_admin:
        count = db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.system_role == "admin", User.is_active.is_(True))
        )
        if count is not None and count <= 1:
            raise APIError(409, "last_admin", "Phải giữ ít nhất một quản trị viên đang hoạt động.")
    changed = [name for name, value in changes.items() if getattr(target, name) != value]
    if "is_active" in changed and changes["is_active"] is False:
        revoke_sessions(db, target.id)
    for name, value in changes.items():
        setattr(target, name, value)
    audit_change(db, actor, target.id, "user", "update", changed)
    commit_change(db)
    db.refresh(target)
    return target


def reset_password(db: Session, actor: User, user_id: UUID, password: str) -> None:
    db.execute(text(ADMIN_SET_LOCK))
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404)
    lock_credentials(db, target.email)
    db.refresh(target, with_for_update=True)
    recheck_admin(db, actor)
    target.password_hash = hash_password(password)
    revoke_sessions(db, target.id)
    audit_change(db, actor, target.id, "user", "reset_password", ["password"])
    commit_change(db)


def patch_record(
    db: Session, actor: User, record: Course | Class, data: CourseUpdate | ClassUpdate
) -> None:
    db.refresh(record, with_for_update=True)
    recheck_admin(db, actor)
    changes = {
        name: value
        for name, value in data.model_dump(exclude_unset=True).items()
        if getattr(record, name) != value
    }
    if isinstance(record, Class) and "status" in changes:
        db.execute(
            update(Class)
            .where(Class.id == record.id)
            .values(content_version=Class.content_version + 1)
        )
    for name, value in changes.items():
        setattr(record, name, value)
    audit_change(
        db,
        actor,
        record.id,
        "course" if isinstance(record, Course) else "class",
        "update",
        list(changes),
    )
    commit_change(db)
    db.refresh(record)


def delete_record(db: Session, actor: User, record: Course | Class) -> None:
    db.refresh(record, with_for_update=True)
    recheck_admin(db, actor)
    if isinstance(record, Course):
        references: list[Any] = [Class.course_id == record.id]
        kind, message = "course", "Học phần còn lớp học phần; không thể xóa."
    else:
        references = [
            model.class_id == record.id
            for model in (
                ClassMember,
                Lesson,
                Material,
                Assignment,
                PracticeQuestion,
                ChatSession,
                LearningEvent,
            )
        ]
        kind, message = "class", "Lớp còn dữ liệu. Hãy đóng lớp thay vì xóa."
    for condition in references:
        if db.scalar(select(condition).where(condition).limit(1)) is not None:
            raise APIError(409, f"{kind}_in_use", message)
    audit_change(db, actor, record.id, kind, "delete", [])
    db.delete(record)
    commit_change(db, f"{kind}_in_use", message)


def update_member(
    db: Session, actor: User, class_id: UUID, user_id: UUID, data: MemberUpdate
) -> ClassMember:
    member = db.scalar(
        select(ClassMember)
        .where(ClassMember.class_id == class_id, ClassMember.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if member is None:
        raise HTTPException(404)
    recheck_admin(db, actor)
    changed = member.role != data.role
    member.role = data.role
    audit_change(db, actor, member.id, "class_member", "change_role", ["role"] if changed else [])
    commit_change(db)
    db.refresh(member)
    return member


def save_created(
    db: Session, actor: User, record: User | Course | Class | ClassMember, target_type: str
) -> None:
    try:
        db.add(record)
        db.flush()
        recheck_admin(db, actor)
        db.add(
            AuditEvent(
                actor_id=actor.id,
                action="create",
                target_type=target_type,
                target_id=record.id,
                detail={},
            )
        )
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise APIError(
            409, "conflict", "Dữ liệu đã tồn tại hoặc tham chiếu không hợp lệ."
        ) from None


def audit_deleted(db: Session, actor: User, target_id: UUID, target_type: str) -> None:
    if target_type == "class_member":
        member = db.scalar(select(ClassMember).where(ClassMember.id == target_id).with_for_update())
        if member is None:
            raise HTTPException(404)
    recheck_admin(db, actor)
    db.add(
        AuditEvent(
            actor_id=actor.id,
            action="delete",
            target_type=target_type,
            target_id=target_id,
            detail={},
        )
    )
