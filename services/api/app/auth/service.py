from datetime import UTC, datetime, timedelta
from math import ceil
from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.auth.models import LoginAttempt, SessionToken, User
from app.auth.schemas import MembershipView, MeView
from app.auth.security import hash_password, token_hash, verify_password
from app.config import get_settings
from app.courses.models import Class, ClassMember, Course
from app.errors import APIError

MAX_FAILURES = 5
LOGIN_WINDOW = timedelta(minutes=15)


def me(db: Session, user: User) -> MeView:
    rows = db.execute(
        select(Class, Course, ClassMember.role)
        .join(Course, Course.id == Class.course_id)
        .join(ClassMember, ClassMember.class_id == Class.id)
        .where(ClassMember.user_id == user.id)
        .order_by(Class.code, Class.id)
    )
    return MeView(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        system_role=user.system_role,
        classes=[
            MembershipView(
                class_id=c.id,
                class_code=c.code,
                course_code=course.code,
                course_name=course.name,
                role=role,
            )
            for c, course, role in rows
        ],
    )


def lock_credentials(db: Session, email: str) -> None:
    # Shared by login, reset, account locking and password changes across API processes.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 0))"), {"email": email})


def check_attempts(db: Session, email: str) -> tuple[datetime, int]:
    now = datetime.now(UTC)
    window_start = now - LOGIN_WINDOW
    failure_times = list(
        db.scalars(
            select(LoginAttempt.attempted_at)
            .where(
                LoginAttempt.email == email,
                LoginAttempt.succeeded.is_(False),
                LoginAttempt.attempted_at > window_start,
            )
            .order_by(LoginAttempt.attempted_at)
        )
    )
    failures = len(failure_times)
    if failures >= MAX_FAILURES:
        # The lock lifts once enough failures age out of the rolling window.
        unlock_at = failure_times[failures - MAX_FAILURES] + LOGIN_WINDOW
        retry_after = max(1, ceil((unlock_at - now).total_seconds()))
        raise APIError(
            429,
            "too_many_attempts",
            "Bạn đã thử quá nhiều lần. Vui lòng thử lại sau.",
            {"retry_after_seconds": retry_after},
        )
    return now, failures


def revoke_sessions(db: Session, user_id: UUID, keep_id: UUID | None = None) -> None:
    query = update(SessionToken).where(
        SessionToken.user_id == user_id, SessionToken.revoked_at.is_(None)
    )
    if keep_id is not None:
        query = query.where(SessionToken.id != keep_id)
    db.execute(query.values(revoked_at=datetime.now(UTC)))


def change_password(
    db: Session, user: User, session: SessionToken, current_password: str, new_password: str
) -> str:
    lock_credentials(db, user.email)
    db.refresh(user)
    db.refresh(session)
    if (
        not user.is_active
        or session.revoked_at is not None
        or session.expires_at <= datetime.now(UTC)
    ):
        raise APIError(401, "unauthorized", "Vui lòng đăng nhập lại.")
    now, failures = check_attempts(db, user.email)
    succeeded = verify_password(current_password, user.password_hash)
    db.add(LoginAttempt(email=user.email, attempted_at=now, succeeded=succeeded))
    if not succeeded:
        db.commit()
        raise APIError(
            400,
            "invalid_current_password",
            "Mật khẩu hiện tại không đúng.",
            {"attempts_remaining": MAX_FAILURES - failures - 1},
        )
    user.password_hash = hash_password(new_password)
    revoke_sessions(db, user.id, session.id)
    token = token_urlsafe(32)
    session.token_hash = token_hash(token)
    db.commit()
    return token


def login(db: Session, email: str, password: str, user_agent: str | None) -> tuple[User, str]:
    lock_credentials(db, email)
    now, failures = check_attempts(db, email)
    user = db.scalar(
        select(User).where(User.email == email).execution_options(populate_existing=True)
    )
    valid = verify_password(password, user.password_hash if user else None)
    succeeded = valid and user is not None and user.is_active
    db.add(LoginAttempt(email=email, attempted_at=now, succeeded=succeeded))
    if not succeeded or user is None:
        # Failed attempts must persist even though the HTTP request is rejected.
        db.commit()
        raise APIError(
            401,
            "invalid_credentials",
            "Email hoặc mật khẩu không đúng.",
            {"attempts_remaining": MAX_FAILURES - failures - 1},
        )
    token = token_urlsafe(32)
    db.add(
        SessionToken(
            user_id=user.id,
            token_hash=token_hash(token),
            expires_at=now + timedelta(hours=get_settings().session_ttl_hours),
            user_agent=user_agent,
        )
    )
    db.commit()
    return user, token
