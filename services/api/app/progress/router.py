from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.locking import lock_actor
from app.courses.models import Class, ClassMember, Course
from app.db import get_db
from app.deps import class_role, require_class_lecturer, require_class_member, require_user
from app.materials.models import Chunk, Material, MaterialVersion
from app.materials.policy import can_read_version
from app.progress import gradebook, workbench
from app.progress.models import ReadingPosition
from app.progress.schemas import EventInput, ProgressResponse, StudentProgress
from app.progress.service import class_progress as batch_class_progress
from app.progress.service import receive_event, student_progress

router = APIRouter(prefix="/api", tags=["reading"])


@router.post("/events", status_code=204)
def post_event(
    data: EventInput, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> Response:
    receive_event(db, user, data)
    return Response(status_code=204)


@router.get("/classes/{class_id}/progress/me", response_model=ProgressResponse)
def my_progress(
    response: Response,
    classroom: Class = Depends(require_class_member),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> ProgressResponse:
    if class_role(db, user, classroom.id) != "student":
        raise HTTPException(403)
    response.headers["Cache-Control"] = "private, no-store"
    return student_progress(db, classroom.id, user.id)


@router.get("/classes/{class_id}/progress", response_model=list[StudentProgress])
def class_progress(
    response: Response,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
) -> list[StudentProgress]:
    response.headers["Cache-Control"] = "private, no-store"
    students = db.scalars(
        select(User)
        .join(ClassMember)
        .where(
            ClassMember.class_id == classroom.id,
            ClassMember.role == "student",
        )
        .order_by(User.full_name, User.id)
    ).all()
    progress_by_student = batch_class_progress(db, classroom.id, [s.id for s in students])
    rows = []
    for student in students:
        progress = progress_by_student[student.id]
        rows.append(
            StudentProgress(
                **progress.model_dump(),
                user_id=student.id,
                full_name=student.full_name,
                last_activity_at=progress.activity.last_activity_at,
            )
        )
    return rows


@router.get("/classes/{class_id}/gradebook")
def class_gradebook(
    response: Response,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
) -> gradebook.Gradebook:
    """UX8: students x assignments for the class's lecturers; no ranking."""
    response.headers["Cache-Control"] = "private, no-store"
    return gradebook.build(db, classroom.id)


@router.get("/classes/{class_id}/workbench")
def class_workbench(
    response: Response,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
) -> workbench.Workbench:
    """UX8: pending work and a 7-day summary of this class, for its lecturers."""
    response.headers["Cache-Control"] = "private, no-store"
    return workbench.build(db, classroom.id)


@router.get("/classes/{class_id}/gradebook.csv")
def class_gradebook_csv(
    include_drafts: bool = False,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
) -> Response:
    body = gradebook.to_csv(gradebook.build(db, classroom.id), include_drafts)
    name = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "-" for c in classroom.code)
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="bang-diem-{name}.csv"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


class PositionInput(BaseModel):
    material_id: UUID
    version_id: UUID
    page_index: int = Field(ge=0, strict=True)


class ContinueResponse(PositionInput):
    material_title: str
    class_id: UUID
    course_name: str
    page_label: str
    updated_at: datetime


@router.put("/reading-position", status_code=204)
def save_position(
    data: PositionInput, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> Response:
    # Lock order (RV38): class, material, version, membership, account. Publication
    # takes the class before the material, so the class must come first here too.
    class_id = db.scalar(select(Material.class_id).where(Material.id == data.material_id))
    if class_id is not None:
        db.execute(select(Class.id).where(Class.id == class_id).with_for_update(read=True))
    # Shared locks keep publication/revocation from changing the source before commit.
    material = db.scalar(
        select(Material).where(Material.id == data.material_id).with_for_update(read=True)
    )
    version = db.scalar(
        select(MaterialVersion)
        .where(MaterialVersion.id == data.version_id)
        .with_for_update(read=True)
    )
    if material is not None:
        # Hold the reader's access through commit (RV38, I1): removal, closure and
        # deactivation wait for these locks, so the check below stays current.
        db.execute(
            select(ClassMember.id)
            .where(ClassMember.class_id == material.class_id, ClassMember.user_id == user.id)
            .with_for_update(read=True)
        )
        lock_actor(db, user)
    if (
        material is None
        or version is None
        or version.material_id != material.id
        or material.active_version_id != version.id
        or not can_read_version(db, user, version)
    ):
        raise HTTPException(404)
    if version.page_count is None or data.page_index >= version.page_count:
        raise HTTPException(422)
    statement = insert(ReadingPosition).values(user_id=user.id, **data.model_dump())
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[ReadingPosition.user_id, ReadingPosition.material_id],
            set_={
                "version_id": data.version_id,
                "page_index": data.page_index,
                "updated_at": func.clock_timestamp(),
            },
        )
    )
    db.commit()
    return Response(status_code=204)


@router.get("/me/continue", response_model=ContinueResponse | None)
def continue_reading(
    response: Response, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> ContinueResponse | None:
    response.headers["Cache-Control"] = "private, no-store"
    rows = db.execute(
        select(ReadingPosition, Material, MaterialVersion, Class, Course)
        .join(Material, Material.id == ReadingPosition.material_id)
        .join(MaterialVersion, MaterialVersion.id == ReadingPosition.version_id)
        .join(Class, Class.id == Material.class_id)
        .join(Course, Course.id == Class.course_id)
        .where(
            ReadingPosition.user_id == user.id,
            Material.active_version_id == MaterialVersion.id,
            MaterialVersion.status == "published",
            Class.status == "open",
        )
        .order_by(ReadingPosition.updated_at.desc(), ReadingPosition.material_id)
    )
    for position, material, version, classroom, course in rows:
        if not can_read_version(db, user, version):
            continue
        label = db.scalar(
            select(Chunk.page_label)
            .where(
                Chunk.version_id == version.id,
                Chunk.page_index == position.page_index,
            )
            .order_by(Chunk.ordinal)
            .limit(1)
        )
        return ContinueResponse(
            material_id=material.id,
            material_title=material.title,
            class_id=classroom.id,
            course_name=course.name,
            version_id=version.id,
            page_index=position.page_index,
            page_label=label or str(position.page_index + 1),
            updated_at=position.updated_at,
        )
    return None
