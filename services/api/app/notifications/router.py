from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.locking import recheck_class_role
from app.courses.models import Class
from app.db import get_db
from app.deps import class_role, require_class_lecturer, require_class_member, require_user
from app.notifications.models import Announcement
from app.notifications.schemas import (
    AnnouncementCreate,
    AnnouncementOut,
    AnnouncementUpdate,
    MarkRead,
    NotificationList,
)
from app.notifications.service import list_notifications, mark_read, notify_class_students

router = APIRouter(prefix="/api", tags=["notifications"])


def _out(db: Session, item: Announcement) -> AnnouncementOut:
    author = db.get(User, item.created_by)
    return AnnouncementOut(
        id=item.id,
        class_id=item.class_id,
        title=item.title,
        body=item.body,
        pinned=item.pinned,
        created_at=item.created_at,
        updated_at=item.updated_at,
        author_name=author.full_name if author else "",
    )


@router.get("/classes/{class_id}/announcements", response_model=list[AnnouncementOut])
def class_announcements(
    response: Response,
    classroom: Class = Depends(require_class_member),
    db: Session = Depends(get_db),
) -> list[AnnouncementOut]:
    response.headers["Cache-Control"] = "private, no-store"
    rows = db.scalars(
        select(Announcement)
        .where(Announcement.class_id == classroom.id)
        .order_by(Announcement.pinned.desc(), Announcement.created_at.desc())
        .limit(50)
    )
    return [_out(db, item) for item in rows]


@router.post("/classes/{class_id}/announcements", response_model=AnnouncementOut, status_code=201)
def create_announcement(
    data: AnnouncementCreate,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> AnnouncementOut:
    db.execute(select(Class.id).where(Class.id == classroom.id).with_for_update(key_share=True))
    recheck_class_role(db, user, classroom.id)
    item = Announcement(**data.model_dump(), class_id=classroom.id, created_by=user.id)
    db.add(item)
    db.flush()
    notify_class_students(
        db, classroom.id, "announcement", "announcement", item.id, data.title, actor_id=user.id
    )
    db.commit()
    db.refresh(item)
    return _out(db, item)


def _lecturer_announcement(db: Session, user: User, id: UUID) -> Announcement:
    item = db.get(Announcement, id)
    if item is None or class_role(db, user, item.class_id) is None:
        raise HTTPException(404)
    require_class_member(item.class_id, db, user)
    if class_role(db, user, item.class_id) != "lecturer":
        raise HTTPException(403)
    db.execute(select(Class.id).where(Class.id == item.class_id).with_for_update(key_share=True))
    recheck_class_role(db, user, item.class_id)
    return item


@router.patch("/announcements/{id}", response_model=AnnouncementOut)
def update_announcement(
    id: UUID,
    data: AnnouncementUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> AnnouncementOut:
    item = _lecturer_announcement(db, user, id)
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(item, key, value.strip() if key == "title" else value)
    db.commit()
    db.refresh(item)
    return _out(db, item)


@router.delete("/announcements/{id}", status_code=204)
def delete_announcement(
    id: UUID, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> Response:
    item = _lecturer_announcement(db, user, id)
    db.delete(item)
    db.commit()
    return Response(status_code=204)


@router.get("/me/notifications", response_model=NotificationList)
def my_notifications(
    response: Response,
    limit: int = Query(default=30, ge=1, le=100),
    before: datetime | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> NotificationList:
    response.headers["Cache-Control"] = "private, no-store"
    return list_notifications(db, user, limit=limit, before=before)


@router.post("/me/notifications/read", status_code=204)
def read_notifications(
    data: MarkRead, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> Response:
    mark_read(db, user, data.ids, data.all)
    return Response(status_code=204)
