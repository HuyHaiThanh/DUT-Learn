"""UX1: who is notified of what, and whether a notification still leads anywhere."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import exists, insert, literal, select, update
from sqlalchemy.orm import Session

from app.assignments.models import Assignment, Submission
from app.auth.models import User
from app.courses.models import Class, ClassMember
from app.materials.models import Material, MaterialVersion
from app.notifications.models import Announcement, Notification, NotificationType
from app.notifications.schemas import NotificationList, NotificationOut, Target

DUE_SOON = timedelta(hours=24)


def notify_class_students(
    db: Session,
    class_id: UUID,
    type: NotificationType,
    ref_type: str,
    ref_id: UUID,
    title: str,
    *,
    actor_id: UUID | None = None,
) -> None:
    """Fan out to every student of the class, in the caller's transaction."""
    members = select(
        ClassMember.user_id,
        literal(class_id),
        literal(type),
        literal(ref_type),
        literal(ref_id),
        literal(title[:200]),
    ).where(ClassMember.class_id == class_id, ClassMember.role == "student")
    if actor_id is not None:
        members = members.where(ClassMember.user_id != actor_id)
    db.execute(
        insert(Notification).from_select(
            ["user_id", "class_id", "type", "ref_type", "ref_id", "title"], members
        )
    )


def notify_class_lecturers(
    db: Session,
    class_id: UUID,
    type: NotificationType,
    ref_type: str,
    ref_id: UUID,
    title: str,
    *,
    actor_id: UUID | None = None,
) -> None:
    members = select(ClassMember.user_id).where(
        ClassMember.class_id == class_id, ClassMember.role == "lecturer"
    )
    notify_users(
        db,
        [u for u in db.scalars(members) if u != actor_id],
        class_id,
        type,
        ref_type,
        ref_id,
        title,
    )


def notify_users(
    db: Session,
    user_ids: Iterable[UUID],
    class_id: UUID,
    type: NotificationType,
    ref_type: str,
    ref_id: UUID,
    title: str,
) -> None:
    for user_id in set(user_ids):
        db.add(
            Notification(
                user_id=user_id,
                class_id=class_id,
                type=type,
                ref_type=ref_type,
                ref_id=ref_id,
                title=title[:200],
            )
        )


def _material_target(db: Session, user_id: UUID, role: str, material_id: UUID) -> Target | None:
    material = db.get(Material, material_id)
    if material is None or material.active_version_id is None:
        return None
    version = db.get(MaterialVersion, material.active_version_id)
    if version is None or version.status != "published":
        return None
    if role != "lecturer" and material.visibility != "students":
        return None
    return Target(
        kind="material", class_id=material.class_id, id=material.id, version_id=version.id
    )


def _assignment_target(db: Session, role: str, assignment_id: UUID) -> Target | None:
    item = db.get(Assignment, assignment_id)
    if item is None or (role != "lecturer" and item.status == "draft"):
        return None
    return Target(kind="assignment", class_id=item.class_id, id=item.id)


def resolve_target(db: Session, user: User, item: Notification, role: str | None) -> Target | None:
    """The destination if the reader can open it now, else None (I2: re-checked on read)."""
    if role is None:
        return None
    if item.ref_type == "material":
        target = _material_target(db, user.id, role, item.ref_id)
    elif item.ref_type == "assignment":
        target = _assignment_target(db, role, item.ref_id)
    elif item.ref_type == "announcement":
        found = db.get(Announcement, item.ref_id)
        target = (
            None if found is None else Target(kind="class", class_id=found.class_id, id=found.id)
        )
    elif item.ref_type == "question":
        # UX5: the question must still be visible to this reader (hidden, private).
        from app.questions.models import ClassQuestion
        from app.questions.policy import viewer_role

        question = db.get(ClassQuestion, item.ref_id)
        target = (
            Target(kind="question", class_id=question.class_id, id=question.id)
            if question is not None and viewer_role(db, user, question) is not None
            else None
        )
    elif item.ref_type == "practice":
        # UX7: only `practice_reported` uses this, and only lecturers of the class may follow it.
        from app.practice.models import PracticeQuestion

        practice = db.get(PracticeQuestion, item.ref_id)
        target = (
            Target(kind="practice", class_id=practice.class_id, id=practice.id)
            if practice is not None and role == "lecturer"
            else None
        )
    else:
        target = None
    # A target always belongs to the notification's class; anything else is not followed.
    return target if target is not None and target.class_id == item.class_id else None


def _roles(db: Session, user: User) -> dict[UUID, tuple[str, str]]:
    """class_id → (role, class code) for classes the user can still open."""
    rows = db.execute(
        select(ClassMember.class_id, ClassMember.role, Class.code, Class.status)
        .join(Class, Class.id == ClassMember.class_id)
        .where(ClassMember.user_id == user.id)
    )
    return {
        class_id: (role, code)
        for class_id, role, code, status in rows
        if role == "lecturer" or status == "open"
    }


def list_notifications(
    db: Session, user: User, *, limit: int, before: datetime | None
) -> NotificationList:
    roles = _roles(db, user)
    query = (
        select(Notification)
        # Filter the classes in SQL, so notices of left or closed classes never fill the page.
        .where(Notification.user_id == user.id, Notification.class_id.in_(list(roles)))
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    )
    if before is not None:
        query = query.where(Notification.created_at < before)
    items = []
    for item in db.scalars(query):
        role, code = roles.get(item.class_id, (None, ""))
        if role is None:
            # Left the class or the class closed: the old notice says nothing of it now.
            continue
        if item.type == "practice_reported" and role != "lecturer":
            # UX7: the title quotes the reported question; a former lecturer no longer sees it.
            continue
        items.append(
            NotificationOut(
                id=str(item.id),
                type=item.type,
                class_id=item.class_id,
                class_code=code,
                title=item.title,
                created_at=item.created_at,
                read_at=item.read_at,
                target=resolve_target(db, user, item, role),
            )
        )
    open_classes = [cid for cid, (role, _) in roles.items() if role == "student"]
    unread = db.scalars(
        select(Notification.class_id).where(
            Notification.user_id == user.id, Notification.read_at.is_(None)
        )
    ).all()
    now = datetime.now(UTC)
    due = db.scalars(
        select(Assignment)
        .where(
            Assignment.class_id.in_(open_classes),
            Assignment.status == "published",
            Assignment.due_at > now,
            Assignment.due_at <= now + DUE_SOON,
            ~exists().where(
                Submission.assignment_id == Assignment.id, Submission.student_id == user.id
            ),
        )
        .order_by(Assignment.due_at)
    ).all()
    due_soon = [
        NotificationOut(
            id=f"due:{item.id}",
            type="due_soon",
            class_id=item.class_id,
            class_code=roles[item.class_id][1],
            title=item.title,
            created_at=item.due_at or now,
            read_at=None,
            target=Target(kind="assignment", class_id=item.class_id, id=item.id),
        )
        for item in due
    ]
    return NotificationList(
        items=items,
        due_soon=due_soon,
        unread_count=sum(1 for class_id in unread if class_id in roles),
    )


def mark_read(db: Session, user: User, ids: list[UUID], everything: bool) -> None:
    query = update(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None)
    )
    if not everything:
        if not ids:
            return
        query = query.where(Notification.id.in_(ids))
    db.execute(query.values(read_at=datetime.now(UTC)))
    db.commit()
