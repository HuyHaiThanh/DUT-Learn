"""Refresh authorization under shared locks after acquiring a write target."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.models import Class, ClassMember
from app.deps import ClassRole, require_class_lecturer, require_class_member


def lock_actor(db: Session, user: User) -> User:
    current = db.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if current is None or not current.is_active:
        raise HTTPException(403)
    return current


def recheck_admin(db: Session, user: User) -> None:
    # Check the row read under the shared lock: the caller's instance may belong
    # to another session (tests) or carry stale attributes.
    if lock_actor(db, user).system_role != "admin":
        raise HTTPException(403)


def lock_reader(db: Session, user: User, class_id: UUID) -> None:
    """Share-lock account, class and membership (tutor order); callers then re-read access."""
    lock_actor(db, user)
    db.execute(select(Class.id).where(Class.id == class_id).with_for_update(read=True))
    db.execute(
        select(ClassMember.id)
        .where(ClassMember.class_id == class_id, ClassMember.user_id == user.id)
        .with_for_update(read=True)
    )


def recheck_student(db: Session, user: User, class_id: UUID) -> None:
    """Re-read a student's access under shared locks held through commit.

    Same order as tutor answers: account, class, membership. Deactivation, class
    status changes and membership removal wait for these locks, so a student
    write commits only while the account, open class and enrolment still stand.
    """
    lock_actor(db, user)
    status = db.scalar(select(Class.status).where(Class.id == class_id).with_for_update(read=True))
    role = db.scalar(
        select(ClassMember.role)
        .where(ClassMember.class_id == class_id, ClassMember.user_id == user.id)
        .with_for_update(read=True)
    )
    if role is None or status != "open":
        raise HTTPException(404)
    if role != "student":
        raise HTTPException(403)


def recheck_class_role(
    db: Session, user: User, class_id: UUID, required: ClassRole = "lecturer"
) -> None:
    lock_actor(db, user)
    role = db.scalar(
        select(ClassMember.role)
        .where(ClassMember.class_id == class_id, ClassMember.user_id == user.id)
        .with_for_update(read=True)
    )
    if role is None:
        raise HTTPException(404)
    # Keep the common class policy authoritative; these reads now remain stable
    # through commit because demotion/removal must wait for the shared row lock.
    classroom = require_class_member(class_id, db, user)
    if required == "lecturer":
        require_class_lecturer(classroom, db, user)
    else:
        from app.deps import class_role

        if class_role(db, user, class_id) != required:
            raise HTTPException(403)
