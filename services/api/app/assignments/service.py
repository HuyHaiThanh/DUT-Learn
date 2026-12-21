from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import idempotency
from app.assignments.files import (
    SubmissionInput,
    assignment_files,
    discard,
    file_data,
    store,
    submission_files,
)
from app.assignments.models import (
    Assignment,
    GradeRevision,
    Submission,
    SubmissionFile,
    SubmissionVersion,
)
from app.assignments.schemas import (
    AssignmentCreate,
    AssignmentResponse,
    AssignmentUpdate,
    GradeCreate,
    GradePublish,
    SubmissionCreate,
)
from app.auth.models import User
from app.courses.locking import recheck_class_role, recheck_student
from app.courses.models import Class, ClassMember, Lesson
from app.deps import ClassRole, class_role, require_class_member
from app.errors import APIError
from app.materials.storage import LocalStorage, Storage
from app.notifications.service import notify_class_students, notify_users
from app.progress.events import record_event


def precheck(db: Session, user: User, id: UUID, role: ClassRole) -> None:
    """Cheap check before an upload body is read (no row locks): unknown or hidden → 404,
    wrong role → 403. The handler checks again under its locks."""
    class_id, status = db.execute(
        select(Assignment.class_id, Assignment.status).where(Assignment.id == id)
    ).one_or_none() or (None, None)
    if class_id is None:
        raise HTTPException(404)
    try:
        access(db, user, class_id)
        current = class_role(db, user, class_id)
        if status == "draft" and current != "lecturer":
            raise HTTPException(404)
        if current != role:
            raise HTTPException(403)
    finally:
        db.rollback()


def access(db: Session, user: User, class_id: UUID, role: ClassRole | None = None) -> None:
    require_class_member(class_id, db, user)
    if role is not None and class_role(db, user, class_id) != role:
        raise HTTPException(403)


def assignment(db: Session, user: User, id: UUID, role: ClassRole | None = None) -> Assignment:
    item = db.scalar(select(Assignment).where(Assignment.id == id).with_for_update())
    if item is None:
        raise HTTPException(404)
    access(db, user, item.class_id, role)
    if item.status == "draft" and class_role(db, user, item.class_id) != "lecturer":
        raise HTTPException(404)
    return item


def lesson_check(db: Session, class_id: UUID, lesson_id: UUID | None) -> None:
    if lesson_id is not None:
        lesson = db.scalar(
            select(Lesson).where(Lesson.id == lesson_id).with_for_update(read=True, key_share=True)
        )
        if lesson is None or lesson.class_id != class_id:
            raise HTTPException(404)


def versions(db: Session, item: Assignment, student_id: UUID) -> list[SubmissionVersion]:
    return list(
        db.scalars(
            select(SubmissionVersion)
            .join(Submission)
            .where(Submission.assignment_id == item.id, Submission.student_id == student_id)
            .order_by(SubmissionVersion.version_no)
        )
    )


def revisions(db: Session, version_id: UUID, published: bool = False) -> list[GradeRevision]:
    query = select(GradeRevision).where(GradeRevision.submission_version_id == version_id)
    if published:
        query = query.where(GradeRevision.status == "published")
    return list(db.scalars(query.order_by(GradeRevision.revision_no)))


def grade_data(item: GradeRevision) -> dict[str, Any]:
    return {
        "revision_id": item.id,
        "revision_no": item.revision_no,
        "status": item.status,
        "grade": float(item.grade) if item.grade is not None else None,
        "comment": item.comment,
        "criteria_snapshot": item.criteria_snapshot,
        "published_at": item.published_at,
        "published_by": item.published_by,
    }


def version_data(
    item: Assignment,
    version: SubmissionVersion,
    db: Session | None = None,
    files: dict[UUID, list[SubmissionFile]] | None = None,
) -> dict[str, Any]:
    """With `db` (one version) or a prefetched `files` map, include the version's files."""
    extra: dict[str, Any] = {}
    if files is None and db is not None:
        files = submission_files(db, [version.id])
    if files is not None:
        extra["files"] = [file_data(f) for f in files.get(version.id, [])]
    return {
        **extra,
        "id": version.id,
        "version_id": version.id,
        "version_no": version.version_no,
        "content": version.content,
        "submitted_at": version.submitted_at,
        "is_late": item.due_at is not None and version.submitted_at > item.due_at,
    }


def summaries(
    db: Session, user: User, items: list[Assignment], role: ClassRole | None
) -> list[AssignmentResponse]:
    ids = [item.id for item in items]
    own: dict[UUID, list[SubmissionVersion]] = {}
    published: set[UUID] = set()
    counts: dict[UUID, int] = {}
    if role == "student":
        for assignment_id, version in db.execute(
            select(Submission.assignment_id, SubmissionVersion)
            .join(Submission)
            .where(Submission.assignment_id.in_(ids), Submission.student_id == user.id)
            .order_by(SubmissionVersion.version_no)
        ):
            own.setdefault(assignment_id, []).append(version)
        published = set(
            db.scalars(
                select(GradeRevision.submission_version_id).where(
                    GradeRevision.submission_version_id.in_(
                        [v.id for vs in own.values() for v in vs]
                    ),
                    GradeRevision.status == "published",
                )
            )
        )
    else:
        counts = dict(
            db.execute(
                select(Submission.assignment_id, func.count())
                .where(Submission.assignment_id.in_(ids))
                .group_by(Submission.assignment_id)
            ).all()
        )
    attached = assignment_files(db, ids)
    result = []
    for item in items:
        response = AssignmentResponse.model_validate(item)
        response.files = [file_data(f) for f in attached.get(item.id, [])]
        if role == "student":
            versions_ = own.get(item.id, [])
            response.my_versions = len(versions_)
            if versions_:
                response.my_last_submitted_at = versions_[-1].submitted_at
                response.my_is_late = bool(version_data(item, versions_[-1])["is_late"])
                response.my_grade_published = any(v.id in published for v in versions_)
        elif role == "lecturer":
            response.submission_count = counts.get(item.id, 0)
        result.append(response)
    return result


def summary(db: Session, user: User, item: Assignment) -> AssignmentResponse:
    return summaries(db, user, [item], class_role(db, user, item.class_id))[0]


def revision_batches(
    db: Session, version_ids: list[UUID], published: bool = False
) -> dict[UUID, list[GradeRevision]]:
    query = select(GradeRevision).where(GradeRevision.submission_version_id.in_(version_ids))
    if published:
        query = query.where(GradeRevision.status == "published")
    result: dict[UUID, list[GradeRevision]] = {}
    for revision in db.scalars(query.order_by(GradeRevision.revision_no)):
        result.setdefault(revision.submission_version_id, []).append(revision)
    return result


def submit(
    db: Session,
    user: User,
    item: Assignment,
    body: SubmissionInput | SubmissionCreate,
    storage: Storage | None = None,
) -> dict[str, Any]:
    if isinstance(body, SubmissionCreate):
        body = SubmissionInput(content=body.content, idempotency_key=body.idempotency_key, files=[])
    storage = storage if storage is not None else LocalStorage()
    recheck_student(db, user, item.class_id)
    payload: dict[str, Any] = {"assignment_id": str(item.id), "content": body.content}
    if body.files:
        # I7: the same key with other files is a different request (409), not a replay.
        payload["files"] = [[f.filename, f.sha256] for f in body.files]
    existing = idempotency.find(db, user.id, "submission", body.idempotency_key, payload)
    if existing:
        old = db.get(SubmissionVersion, existing[1])
        if old is None:
            raise HTTPException(404)
        return version_data(item, old, db)
    if item.status != "published":
        raise APIError(409, "assignment_closed", "Bài tập đã đóng nộp.")
    submission = db.scalar(
        select(Submission).where(
            Submission.assignment_id == item.id, Submission.student_id == user.id
        )
    )
    if submission is None:
        submission = Submission(assignment_id=item.id, student_id=user.id)
        db.add(submission)
        db.flush()
    own = versions(db, item, user.id)
    version = SubmissionVersion(
        submission_id=submission.id,
        version_no=len(own) + 1,
        content=body.content,
        submitted_at=datetime.now(UTC),
    )
    db.add(version)
    db.flush()
    # Files are written first; if the transaction does not commit they are removed again.
    written = store(storage, f"submissions/{version.id}", body.files)
    try:
        db.add_all(
            SubmissionFile(
                submission_version_id=version.id,
                storage_key=key,
                filename=file.filename,
                size_bytes=len(file.data),
                checksum_sha256=file.sha256,
                content_type=file.content_type,
            )
            for file, key in written
        )
        idempotency.remember(
            db,
            user.id,
            "submission",
            body.idempotency_key,
            payload,
            "submission_version",
            version.id,
        )
        record_event(
            db, user.id, item.class_id, "submission_created", "submission_version", version.id
        )
        db.commit()
    except BaseException as error:
        db.rollback()
        discard(storage, [key for _, key in written])
        if not isinstance(error, IntegrityError):
            raise
        existing = idempotency.find(db, user.id, "submission", body.idempotency_key, payload)
        if existing is None:
            raise
        old = db.get(SubmissionVersion, existing[1])
        if old is None:
            raise HTTPException(404) from None
        return version_data(item, old, db)
    return version_data(item, version, db)


def version_access(db: Session, user: User, id: UUID) -> tuple[Assignment, SubmissionVersion]:
    version = db.scalar(
        select(SubmissionVersion).where(SubmissionVersion.id == id).with_for_update()
    )
    if version is None:
        raise HTTPException(404)
    submission = db.get(Submission, version.submission_id)
    if submission is None:
        raise HTTPException(404)
    # A peer's submission must look missing (404); only the owner learns it exists.
    class_id = db.scalar(
        select(Assignment.class_id).where(Assignment.id == submission.assignment_id)
    )
    if (
        submission.student_id != user.id
        and class_id is not None
        and class_role(db, user, class_id) != "lecturer"
    ):
        raise HTTPException(404)
    return assignment(db, user, submission.assignment_id, "lecturer"), version


def save_grade(db: Session, user: User, id: UUID, body: GradeCreate) -> dict[str, Any]:
    item, version = version_access(db, user, id)
    recheck_class_role(db, user, item.class_id)
    history = revisions(db, version.id)
    if history and history[-1].status == "draft":
        revision = history[-1]
    else:
        revision = GradeRevision(
            submission_version_id=id,
            revision_no=len(history) + 1,
            criteria_snapshot=item.criteria,
            created_by=user.id,
            status="draft",
        )
        db.add(revision)
    revision.criteria_snapshot = item.criteria
    revision.grade = body.grade
    revision.comment = body.comment
    db.commit()
    return grade_data(revision)


def roster(db: Session, item: Assignment) -> list[dict[str, Any]]:
    students = db.scalars(
        select(User)
        .join(ClassMember, ClassMember.user_id == User.id)
        .where(ClassMember.class_id == item.class_id, ClassMember.role == "student")
        .order_by(User.full_name, User.id)
    )
    own_by_student: dict[UUID, list[SubmissionVersion]] = {}
    for student_id, version in db.execute(
        select(Submission.student_id, SubmissionVersion)
        .join(Submission)
        .where(Submission.assignment_id == item.id)
        .order_by(SubmissionVersion.version_no)
    ):
        own_by_student.setdefault(student_id, []).append(version)
    histories = revision_batches(db, [vs[-1].id for vs in own_by_student.values()])
    result = []
    for student in students:
        own = own_by_student.get(student.id, [])
        history = histories.get(own[-1].id, []) if own else []
        result.append(
            {
                "student": {
                    "id": student.id,
                    "full_name": student.full_name,
                    "email": student.email,
                },
                "versions": [
                    {
                        key: value
                        for key, value in version_data(item, v).items()
                        if key in {"id", "version_no", "submitted_at", "is_late"}
                    }
                    for v in own
                ],
                "latest_grade": grade_data(history[-1]) if history else None,
            }
        )
    return result


def create_assignment(
    db: Session, user: User, class_id: UUID, body: AssignmentCreate
) -> AssignmentResponse:
    access(db, user, class_id, "lecturer")
    # Class before lesson, like every insert that references a lesson: a lesson
    # delete holds the class and then needs FOR UPDATE on the lesson row.
    db.execute(select(Class.id).where(Class.id == class_id).with_for_update(key_share=True))
    recheck_class_role(db, user, class_id)
    lesson_check(db, class_id, body.lesson_id)
    item = Assignment(**body.model_dump(), class_id=class_id, created_by=user.id, status="draft")
    db.add(item)
    db.commit()
    return summary(db, user, item)


def update_assignment(
    db: Session, user: User, id: UUID, body: AssignmentUpdate
) -> AssignmentResponse:
    item = assignment(db, user, id, "lecturer")
    values = body.model_dump(exclude_unset=True)
    db.execute(select(Class.id).where(Class.id == item.class_id).with_for_update(key_share=True))
    recheck_class_role(db, user, item.class_id)
    if "lesson_id" in values:
        lesson_check(db, item.class_id, body.lesson_id)
    if "status" in values and (item.status, body.status) not in {
        ("draft", "published"),
        ("published", "closed"),
        ("closed", "published"),
    }:
        raise APIError(409, "invalid_transition", "Không thể chuyển trạng thái bài tập.")
    first_publish = item.status == "draft" and values.get("status") == "published"
    for key, value in values.items():
        setattr(item, key, value)
    if first_publish:
        notify_class_students(
            db,
            item.class_id,
            "assignment_published",
            "assignment",
            item.id,
            f"Bài tập mới: {item.title}",
            actor_id=user.id,
        )
    db.commit()
    return summary(db, user, item)


def publish_grade(db: Session, user: User, id: UUID, body: GradePublish) -> dict[str, Any]:
    revision = db.get(GradeRevision, id)
    if revision is None:
        raise HTTPException(404)
    item, _ = version_access(db, user, revision.submission_version_id)
    recheck_class_role(db, user, item.class_id)
    db.refresh(revision)
    if revision.status != "draft":
        raise APIError(409, "invalid_transition", "Bản chấm đã được công bố.")
    # version_access holds the submission version FOR UPDATE, so this compares
    # against the latest saved draft, not a copy that another tab edited.
    if revision.grade != body.grade or revision.comment != body.comment:
        raise APIError(
            409,
            "grade_changed",
            "Bản chấm vừa được sửa ở nơi khác. Hãy xem lại điểm và nhận xét trước khi công bố.",
        )
    revision.status = "published"
    revision.published_at = datetime.now(UTC)
    revision.published_by = user.id
    student_id = db.scalar(
        select(Submission.student_id)
        .join(SubmissionVersion, SubmissionVersion.submission_id == Submission.id)
        .where(SubmissionVersion.id == revision.submission_version_id)
    )
    if student_id is not None:
        notify_users(
            db,
            [student_id],
            item.class_id,
            "grade_published",
            "assignment",
            item.id,
            f"Đã có điểm: {item.title}",
        )
    db.commit()
    return grade_data(revision)
