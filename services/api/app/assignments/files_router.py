"""UX6 endpoints: assignment files, submission files, archive, submission comments."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assignments import files as F
from app.assignments import service
from app.assignments.models import (
    Assignment,
    AssignmentFile,
    Submission,
    SubmissionComment,
    SubmissionFile,
    SubmissionVersion,
)
from app.auth.models import User
from app.courses.locking import recheck_class_role, recheck_student
from app.courses.models import Class
from app.db import get_db
from app.deps import class_role, get_current_user
from app.errors import APIError
from app.materials.router import get_storage
from app.materials.storage import Storage
from app.notifications.service import notify_class_lecturers, notify_users

router = APIRouter(prefix="/api", tags=["assignments"])


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def _body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("body is required")
        return value


def _lock_lecturer(db: Session, user: User, class_id: UUID) -> None:
    db.execute(select(Class.id).where(Class.id == class_id).with_for_update(key_share=True))
    recheck_class_role(db, user, class_id)


def _lecturer_precheck(
    id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> None:
    service.precheck(db, user, id, "lecturer")


@router.post("/assignments/{id}/files", status_code=201)
def add_assignment_files(
    id: UUID,
    _: None = Depends(_lecturer_precheck),
    incoming: list[F.IncomingFile] = Depends(F.read_files),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: Storage = Depends(get_storage),
) -> list[dict[str, Any]]:
    # Permission precheck (no locks) → files read (async dependency) → this sync handler
    # re-checks and writes under the locks, off the event loop.
    item = service.assignment(db, user, id, "lecturer")
    _lock_lecturer(db, user, item.class_id)
    if item.status == "closed":
        raise APIError(409, "assignment_closed", "Bài tập đã đóng, không thêm tệp đề.")
    if not incoming:
        raise APIError(422, "no_files", "Hãy chọn ít nhất một tệp.")
    count = db.scalar(
        select(func.count()).select_from(AssignmentFile).where(AssignmentFile.assignment_id == id)
    )
    if (count or 0) + len(incoming) > F.MAX_FILES:
        raise APIError(422, "too_many_files", f"Mỗi đề có tối đa {F.MAX_FILES} tệp.")
    written = F.store(storage, f"assignments/{item.id}", incoming)
    try:
        rows = [
            AssignmentFile(
                assignment_id=item.id,
                storage_key=key,
                filename=file.filename,
                size_bytes=len(file.data),
                checksum_sha256=file.sha256,
                content_type=file.content_type,
            )
            for file, key in written
        ]
        db.add_all(rows)
        db.commit()
    except Exception:
        db.rollback()
        F.discard(storage, [key for _, key in written])
        raise
    return [F.file_data(row) for row in rows]


@router.delete("/assignment-files/{id}", status_code=204)
def delete_assignment_file(
    id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: Storage = Depends(get_storage),
) -> Response:
    file = db.get(AssignmentFile, id)
    if file is None:
        raise HTTPException(404)
    item = service.assignment(db, user, file.assignment_id, "lecturer")
    _lock_lecturer(db, user, item.class_id)
    if item.status == "closed":
        raise APIError(409, "assignment_closed", "Bài tập đã đóng, không xóa tệp đề.")
    key = file.storage_key
    db.delete(file)
    db.commit()
    F.discard(storage, [key])
    return Response(status_code=204)


@router.get("/assignment-files/{id}")
def download_assignment_file(
    id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: Storage = Depends(get_storage),
) -> StreamingResponse:
    file = db.get(AssignmentFile, id)
    if file is None:
        raise HTTPException(404)
    # Drafts are hidden from students (404) by the same rule as the assignment itself.
    service.assignment(db, user, file.assignment_id)
    key, name = file.storage_key, file.filename
    db.rollback()
    return F.download(storage, key, name)


def _own_or_lecturer(
    db: Session, user: User, version_id: UUID
) -> tuple[Assignment, Submission, SubmissionVersion, str]:
    """The submission's student or a lecturer of its class; anyone else gets 404."""
    version = db.get(SubmissionVersion, version_id)
    submission = db.get(Submission, version.submission_id) if version is not None else None
    if version is None or submission is None:
        raise HTTPException(404)
    item = service.assignment(db, user, submission.assignment_id)
    role = class_role(db, user, item.class_id)
    if role == "lecturer":
        return item, submission, version, "lecturer"
    if submission.student_id != user.id:
        raise HTTPException(404)
    return item, submission, version, "student"


@router.get("/submission-files/{id}")
def download_submission_file(
    id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: Storage = Depends(get_storage),
) -> StreamingResponse:
    file = db.get(SubmissionFile, id)
    if file is None:
        raise HTTPException(404)
    _own_or_lecturer(db, user, file.submission_version_id)
    key, name = file.storage_key, file.filename
    db.rollback()
    return F.download(storage, key, name)


@router.get("/submission-versions/{id}/archive")
def download_archive(
    id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: Storage = Depends(get_storage),
) -> StreamingResponse:
    item, version = service.version_access(db, user, id)
    submission = db.get(Submission, version.submission_id)
    student = db.get(User, submission.student_id) if submission is not None else None
    files = F.submission_files(db, [version.id]).get(version.id, [])
    who = student.full_name if student else "sinh-vien"
    name = f"{item.title[:60]} - {who} - lan {version.version_no}"
    response = F.archive(storage, version, files, F.clean_filename(name))
    db.rollback()
    return response


@router.get("/submission-versions/{id}/comments")
def list_comments(
    id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    _, submission, _, _ = _own_or_lecturer(db, user, id)
    rows = db.scalars(
        select(SubmissionComment)
        .where(SubmissionComment.submission_id == submission.id)
        .order_by(SubmissionComment.created_at, SubmissionComment.id)
    ).all()
    return [F.comment_data(db, row, user) for row in rows]


@router.post("/submission-versions/{id}/comments", status_code=201)
def add_comment(
    id: UUID,
    body: CommentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    item, submission, _, role = _own_or_lecturer(db, user, id)
    if role == "lecturer":
        _lock_lecturer(db, user, item.class_id)
    else:
        recheck_student(db, user, item.class_id)
    comment = SubmissionComment(submission_id=submission.id, author_id=user.id, body=body.body)
    db.add(comment)
    db.flush()
    title = f"Bình luận bài nộp: {item.title}"
    if role == "lecturer":
        notify_users(
            db,
            [submission.student_id],
            item.class_id,
            "submission_comment",
            "assignment",
            item.id,
            title,
        )
    else:
        notify_class_lecturers(
            db,
            item.class_id,
            "submission_comment",
            "assignment",
            item.id,
            title,
            actor_id=user.id,
        )
    db.commit()
    db.refresh(comment)
    return F.comment_data(db, comment, user)
