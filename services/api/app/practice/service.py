from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import idempotency
from app.auth.models import User
from app.courses.locking import recheck_class_role, recheck_student
from app.courses.models import Class, Lesson
from app.deps import class_role, require_class_lecturer, require_class_member
from app.errors import APIError
from app.materials.models import Chunk, Material, MaterialVersion
from app.materials.policy import can_read_version
from app.practice.models import PracticeAttempt, PracticeQuestion
from app.practice.schemas import (
    AttemptCreate,
    AttemptResult,
    LecturerQuestion,
    PracticeSource,
    QuestionCreate,
    QuestionPatch,
    QuestionSource,
)
from app.progress.events import record_event


def question_sources(db: Session, questions: list[PracticeQuestion]) -> dict[UUID, QuestionSource]:
    keys = {
        q.id: (q.source_version_id, q.source_chunk_id)
        for q in questions
        if q.source_version_id is not None and q.source_chunk_id is not None
    }
    if not keys:
        return {}
    rows = db.execute(
        select(
            Material.id,
            Material.title,
            Material.active_version_id,
            MaterialVersion.id,
            MaterialVersion.status,
            Chunk.id,
            Chunk.page_index,
            Chunk.page_label,
        )
        .join(MaterialVersion, MaterialVersion.material_id == Material.id)
        .join(Chunk, Chunk.version_id == MaterialVersion.id)
        .where(Chunk.id.in_([chunk_id for _, chunk_id in keys.values()]))
    )
    metadata = {
        (row[3], row[5]): QuestionSource(
            material_id=row[0],
            material_title=row[1],
            version_id=row[3],
            page_index=row[6],
            page_label=row[7],
            is_current=row[2] == row[3] and row[4] == "published",
        )
        for row in rows
    }
    return {qid: metadata[key] for qid, key in keys.items() if key in metadata}


def question_source(db: Session, question: PracticeQuestion) -> QuestionSource | None:
    return question_sources(db, [question]).get(question.id)


def lecturer_view(db: Session, question: PracticeQuestion) -> LecturerQuestion:
    return LecturerQuestion.model_validate(question).model_copy(
        update={"source": question_source(db, question)}
    )


def question_for_member(
    db: Session, user: User, question_id: UUID, *, student_visible: bool = True
) -> PracticeQuestion:
    question = db.scalar(
        select(PracticeQuestion)
        .where(PracticeQuestion.id == question_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if question is None:
        raise HTTPException(404)
    require_class_member(question.class_id, db, user)
    if student_visible and class_role(db, user, question.class_id) != "lecturer":
        if question.status != "published" and not (
            question.status == "retired"
            and db.scalar(
                select(PracticeAttempt.id)
                .where(
                    PracticeAttempt.question_id == question.id,
                    PracticeAttempt.student_id == user.id,
                )
                .limit(1)
            )
            is not None
        ):
            raise HTTPException(404)
    return question


def lecturer_question(db: Session, user: User, question_id: UUID) -> PracticeQuestion:
    question = question_for_member(db, user, question_id, student_visible=False)
    classroom = require_class_member(question.class_id, db, user)
    require_class_lecturer(classroom, db, user)
    return question


def require_student(db: Session, user: User, question: PracticeQuestion) -> None:
    if class_role(db, user, question.class_id) != "student":
        raise HTTPException(403)


def validate_lesson(db: Session, class_id: UUID, lesson_id: UUID | None) -> None:
    if lesson_id is not None:
        lesson = db.get(Lesson, lesson_id)
        if lesson is None or lesson.class_id != class_id:
            raise HTTPException(404)


def create_question(
    db: Session, user: User, class_id: UUID, data: QuestionCreate
) -> PracticeQuestion:
    db.execute(select(Class.id).where(Class.id == class_id).with_for_update(key_share=True))
    recheck_class_role(db, user, class_id)
    validate_lesson(db, class_id, data.lesson_id)
    question = PracticeQuestion(
        **data.model_dump(),
        class_id=class_id,
        created_by=user.id,
        origin="lecturer",
        status="draft",
    )
    db.add(question)
    db.commit()
    db.refresh(question)
    return question


def invalid_transition() -> APIError:
    return APIError(409, "invalid_transition", "Không thể chuyển trạng thái câu hỏi.")


def delete_question(db: Session, user: User, question: PracticeQuestion) -> None:
    db.execute(
        select(Class.id).where(Class.id == question.class_id).with_for_update(key_share=True)
    )
    recheck_class_role(db, user, question.class_id)
    if question.status not in {"draft", "approved"} or any(
        db.scalar(query.limit(1)) is not None
        for query in (
            select(PracticeAttempt.id).where(PracticeAttempt.question_id == question.id),
            select(PracticeQuestion.id).where(PracticeQuestion.supersedes_id == question.id),
        )
    ):
        raise invalid_transition()
    db.delete(question)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise invalid_transition() from None


def bump_content_version(db: Session, class_id: UUID) -> None:
    db.execute(
        update(Class)
        .where(Class.id == class_id)
        .values(
            content_version=Class.content_version + 1,
        )
    )


def update_question(
    db: Session, user: User, question: PracticeQuestion, data: QuestionPatch
) -> PracticeQuestion:
    db.execute(
        select(Class.id).where(Class.id == question.class_id).with_for_update(key_share=True)
    )
    recheck_class_role(db, user, question.class_id)
    if question.status == "retired":
        raise invalid_transition()
    changes = data.model_dump(exclude_unset=True)
    try:
        validated = QuestionCreate.model_validate(
            {
                **{name: getattr(question, name) for name in QuestionCreate.model_fields},
                **changes,
            }
        )
    except ValidationError:
        raise APIError(422, "validation_error", "Dữ liệu câu hỏi không hợp lệ.") from None
    validate_lesson(db, question.class_id, validated.lesson_id)
    if question.status == "published":
        previous = question
        question = PracticeQuestion(
            **validated.model_dump(),
            class_id=previous.class_id,
            created_by=user.id,
            origin=previous.origin,
            status="published",
            supersedes_id=previous.id,
            published_at=datetime.now(UTC),
            source_chunk_id=previous.source_chunk_id,
            source_version_id=previous.source_version_id,
            approved_by=previous.approved_by,
            approved_at=previous.approved_at,
        )
        previous.status = "retired"
        db.add(question)
        bump_content_version(db, question.class_id)
    else:
        for name, value in validated.model_dump().items():
            setattr(question, name, value)
        if question.origin == "ai" and question.status == "approved" and changes:
            question.status = "draft"
            question.approved_by = None
            question.approved_at = None
    db.commit()
    db.refresh(question)
    return question


def transition(
    db: Session, user: User, question: PracticeQuestion, action: str
) -> PracticeQuestion:
    # Publishing/retiring bumps the class epoch; keep class before source locks.
    db.execute(
        select(Class.id).where(Class.id == question.class_id).with_for_update(key_share=True)
    )
    if action in {"approve", "publish"} and question.origin == "ai" and question.source_version_id:
        # Shared lock on the source material keeps publish/revoke from changing it before commit.
        db.execute(
            select(Material.id)
            .join(MaterialVersion, MaterialVersion.material_id == Material.id)
            .where(MaterialVersion.id == question.source_version_id)
            .with_for_update(read=True, of=Material)
        )
    recheck_class_role(db, user, question.class_id)
    if action in {"approve", "publish"} and question.origin == "ai" and question.source_version_id:
        source = question_source(db, question)
        if source is None or not source.is_current:
            raise APIError(
                409,
                "source_changed",
                "Học liệu nguồn của câu này đã được thay hoặc thu hồi. Hãy sửa câu hoặc tạo lại.",
            )
    if action == "approve" and question.origin == "ai" and question.status == "draft":
        question.status = "approved"
        question.approved_by = user.id
        question.approved_at = datetime.now(UTC)
    elif action == "publish" and (
        (question.origin == "lecturer" and question.status == "draft")
        or (question.origin == "ai" and question.status == "approved")
    ):
        question.status = "published"
        question.published_at = datetime.now(UTC)
    elif action == "retire" and question.status == "published":
        question.status = "retired"
    else:
        raise invalid_transition()
    if action in {"publish", "retire"}:
        bump_content_version(db, question.class_id)
    db.commit()
    db.refresh(question)
    return question


def student_source(db: Session, user: User, question: PracticeQuestion) -> PracticeSource | None:
    """The question's source passage if this student may open its version now.

    The same rule as the reader (can_read_version): the class's active, published,
    student-visible version. A superseded or revoked source gives null rather than a
    link the reader would refuse, and never exposes a version the student cannot read.
    """
    if question.source_chunk_id is None or question.source_version_id is None:
        return None
    row = db.execute(
        select(Chunk, MaterialVersion, Material)
        .join(MaterialVersion, MaterialVersion.id == Chunk.version_id)
        .join(Material, Material.id == MaterialVersion.material_id)
        .where(
            Chunk.id == question.source_chunk_id,
            Chunk.version_id == question.source_version_id,
            Material.class_id == question.class_id,
        )
    ).first()
    if row is None:
        return None
    chunk, version, material = row
    if not can_read_version(db, user, version):
        return None
    return PracticeSource(
        version_id=version.id,
        material_title=material.title,
        page_index=chunk.page_index,
        page_label=chunk.page_label,
        char_start=chunk.char_start,
        char_end=chunk.char_end,
    )


def attempt_result(attempt: PracticeAttempt, source: PracticeSource | None = None) -> AttemptResult:
    return AttemptResult(
        attempt_id=attempt.id,
        is_correct=attempt.is_correct,
        answer_key=attempt.question_snapshot["answer_key"],
        explanation=attempt.question_snapshot["explanation"],
        submitted_at=attempt.submitted_at,
        source=source,
    )


def submit_attempt(
    db: Session, user: User, question: PracticeQuestion, data: AttemptCreate
) -> AttemptResult:
    require_student(db, user, question)
    recheck_student(db, user, question.class_id)
    payload = {"question_id": str(question.id), "response": data.response}

    def replay() -> AttemptResult | None:
        stored = idempotency.find(db, user.id, "practice_attempt", data.idempotency_key, payload)
        if stored is None:
            return None
        attempt = db.get(PracticeAttempt, stored[1])
        if attempt is None:
            raise HTTPException(404)
        return attempt_result(attempt, student_source(db, user, question))

    existing = replay()
    if existing is not None:
        return existing
    if question.status != "published":
        raise HTTPException(404)
    if not data.response.strip() or (
        question.kind == "mcq"
        and data.response not in {str(i) for i in range(len(question.options or []))}
    ):
        raise APIError(422, "validation_error", "Câu trả lời không hợp lệ.")
    attempt = PracticeAttempt(
        question_id=question.id,
        student_id=user.id,
        response=data.response,
        question_snapshot={
            name: getattr(question, name)
            for name in (
                "kind",
                "stem",
                "options",
                "answer_key",
                "explanation",
            )
        },
        is_correct=data.response == question.answer_key if question.kind == "mcq" else None,
        # Wall-clock time once the locks are held: the column default is the
        # transaction start, which can predate an attempt committed meanwhile.
        submitted_at=datetime.now(UTC),
    )
    try:
        db.add(attempt)
        db.flush()
        idempotency.remember(
            db,
            user.id,
            "practice_attempt",
            data.idempotency_key,
            payload,
            "practice_attempt",
            attempt.id,
        )
        record_event(
            db, user.id, question.class_id, "practice_attempted", "practice_question", question.id
        )
        # Read with the attempt's checks, before commit. The link is a convenience; the
        # reader itself still refuses a version revoked after this point.
        source = student_source(db, user, question)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = replay()
        if existing is not None:
            return existing
        raise
    db.refresh(attempt)
    return attempt_result(attempt, source)
