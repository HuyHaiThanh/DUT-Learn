from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assignments import service
from app.assignments.files import SubmissionInput, discard, submission_files, submission_input
from app.assignments.models import Assignment, AssignmentFile, Submission
from app.assignments.schemas import (
    AssignmentCreate,
    AssignmentResponse,
    AssignmentUpdate,
    GradeCreate,
    GradePublish,
)
from app.auth.models import User
from app.courses.locking import recheck_class_role
from app.courses.models import Class
from app.db import get_db
from app.deps import class_role, get_current_user
from app.errors import APIError
from app.materials.router import get_storage
from app.materials.storage import Storage

router = APIRouter(prefix="/api", tags=["assignments"])


@router.get("/classes/{class_id}/assignments")
def list_assignments(
    class_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[AssignmentResponse]:
    service.access(db, user, class_id)
    # Re-read: the membership may have been removed after the check. Only lecturers see drafts.
    role = class_role(db, user, class_id)
    if role is None:
        raise HTTPException(404)
    query = select(Assignment).where(Assignment.class_id == class_id)
    if role != "lecturer":
        query = query.where(Assignment.status != "draft")
    items = list(db.scalars(query.order_by(Assignment.created_at, Assignment.id)))
    return service.summaries(db, user, items, role)


@router.post("/classes/{class_id}/assignments", status_code=201)
def create_assignment(
    class_id: UUID,
    body: AssignmentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AssignmentResponse:
    return service.create_assignment(db, user, class_id, body)


@router.get("/assignments/{id}")
def get_assignment(
    id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> AssignmentResponse:
    return service.summary(db, user, service.assignment(db, user, id))


@router.patch("/assignments/{id}")
def update_assignment(
    id: UUID,
    body: AssignmentUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AssignmentResponse:
    return service.update_assignment(db, user, id, body)


@router.delete("/assignments/{id}", status_code=204)
def delete_assignment(
    id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: Storage = Depends(get_storage),
) -> Response:
    item = service.assignment(db, user, id, "lecturer")
    db.execute(select(Class.id).where(Class.id == item.class_id).with_for_update(key_share=True))
    recheck_class_role(db, user, item.class_id)
    if (
        item.status != "draft"
        or db.scalar(select(Submission.id).where(Submission.assignment_id == id)) is not None
    ):
        raise APIError(409, "invalid_transition", "Chỉ xóa bài tập nháp chưa có bài nộp.")
    keys = list(
        db.scalars(select(AssignmentFile.storage_key).where(AssignmentFile.assignment_id == id))
    )
    db.delete(item)
    db.commit()
    # The file rows went with the assignment (CASCADE): remove their bytes too.
    discard(storage, keys)
    return Response(status_code=204)


def _student_precheck(
    id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> None:
    service.precheck(db, user, id, "student")


@router.post("/assignments/{id}/submissions")
def submit(
    id: UUID,
    _: None = Depends(_student_precheck),
    body: SubmissionInput = Depends(submission_input),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: Storage = Depends(get_storage),
) -> dict[str, Any]:
    # JSON {content, idempotency_key} as before, or multipart with files (UX6).
    return service.submit(db, user, service.assignment(db, user, id, "student"), body, storage)


@router.get("/assignments/{id}/submissions/me")
def my_submissions(
    id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    item = service.assignment(db, user, id, "student")
    result = []
    versions = service.versions(db, item, user.id)
    histories = service.revision_batches(db, [v.id for v in versions], True)
    files = submission_files(db, [v.id for v in versions])
    for version in versions:
        history = histories.get(version.id, [])
        grade = history[-1] if history else None
        result.append(
            {
                **{
                    key: value
                    for key, value in service.version_data(item, version, files=files).items()
                    if key != "id"
                },
                "grade": {
                    "revision_id": grade.id,
                    "grade": float(grade.grade) if grade.grade is not None else None,
                    "comment": grade.comment,
                    "published_at": grade.published_at,
                }
                if grade
                else None,
            }
        )
    return result


@router.get("/assignments/{id}/submissions")
def submissions(
    id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    return service.roster(db, service.assignment(db, user, id, "lecturer"))


@router.get("/submission-versions/{id}")
def submission_version(
    id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, Any]:
    item, version = service.version_access(db, user, id)
    return {
        **service.version_data(item, version, db),
        "revisions": [service.grade_data(r) for r in service.revisions(db, id)],
    }


@router.post("/submission-versions/{id}/grades")
def save_grade(
    id: UUID,
    body: GradeCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return service.save_grade(db, user, id, body)


@router.post("/grade-revisions/{id}/publish")
def publish_grade(
    id: UUID,
    body: GradePublish,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return service.publish_grade(db, user, id, body)
