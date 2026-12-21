from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.locking import recheck_class_role, recheck_student
from app.courses.models import Class
from app.db import get_db
from app.deps import class_role, get_current_user, require_class_lecturer, require_class_member
from app.errors import APIError
from app.notifications.service import notify_class_lecturers
from app.practice import service
from app.practice.generate import PROMPT_VERSION_PRACTICE, generate_questions
from app.practice.models import PracticeAttempt, PracticeQuestion, PracticeReport
from app.practice.review import review_due
from app.practice.schemas import (
    AttemptCreate,
    AttemptHistory,
    AttemptResult,
    GenerateRequest,
    GenerateResponse,
    LastAttempt,
    LecturerQuestion,
    QuestionCreate,
    QuestionPatch,
    ReportCreate,
    ReportOut,
    StudentQuestion,
)
from app.rag.llm import LLMClient, get_llm_client

router = APIRouter(prefix="/api", tags=["practice"])


def lecturer_question(
    question_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PracticeQuestion:
    return service.lecturer_question(db, user, question_id)


def member_question(
    question_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PracticeQuestion:
    return service.question_for_member(db, user, question_id)


@router.post("/classes/{class_id}/practice", response_model=LecturerQuestion, status_code=201)
def post_question(
    data: QuestionCreate,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> LecturerQuestion:
    return service.lecturer_view(db, service.create_question(db, user, classroom.id, data))


@router.get("/classes/{class_id}/practice")
def list_questions(
    include_retired: bool = False,
    classroom: Class = Depends(require_class_member),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[LecturerQuestion] | list[StudentQuestion]:
    lecturer = class_role(db, user, classroom.id) == "lecturer"
    query = select(PracticeQuestion).where(PracticeQuestion.class_id == classroom.id)
    if not lecturer:
        query = query.where(PracticeQuestion.status == "published")
    elif not include_retired:
        query = query.where(PracticeQuestion.status != "retired")
    questions = db.scalars(query.order_by(PracticeQuestion.created_at, PracticeQuestion.id)).all()
    if lecturer:
        sources = service.question_sources(db, list(questions))
        return [
            LecturerQuestion.model_validate(q).model_copy(update={"source": sources.get(q.id)})
            for q in questions
        ]
    attempts = db.scalars(
        select(PracticeAttempt)
        .join(PracticeQuestion)
        .where(
            PracticeQuestion.class_id == classroom.id,
            PracticeAttempt.student_id == user.id,
        )
        .order_by(PracticeAttempt.submitted_at, PracticeAttempt.id)
    ).all()
    return [_student_view(q, [a for a in attempts if a.question_id == q.id]) for q in questions]


def _student_view(question: PracticeQuestion, own: list[PracticeAttempt]) -> StudentQuestion:
    # `own` holds only the caller's attempts, oldest first.
    return StudentQuestion(
        id=question.id,
        lesson_id=question.lesson_id,
        kind=question.kind,
        stem=question.stem,
        options=question.options,
        my_attempts=len(own),
        my_last_correct=own[-1].is_correct if own else None,
        my_last=LastAttempt(is_correct=own[-1].is_correct, submitted_at=own[-1].submitted_at)
        if own
        else None,
        review_due_at=review_due((a.is_correct, a.submitted_at) for a in own),
    )


@router.get("/classes/{class_id}/practice/review")
def review_questions(
    classroom: Class = Depends(require_class_member),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[StudentQuestion]:
    """UX7: published questions of this class due for review now (at most 10, oldest due first)."""
    if class_role(db, user, classroom.id) != "student":
        raise HTTPException(403)
    rows = db.execute(
        select(PracticeQuestion, PracticeAttempt)
        .join(PracticeAttempt, PracticeAttempt.question_id == PracticeQuestion.id)
        .where(
            PracticeQuestion.class_id == classroom.id,
            PracticeQuestion.status == "published",
            PracticeAttempt.student_id == user.id,
        )
        .order_by(PracticeAttempt.submitted_at, PracticeAttempt.id)
    ).all()
    by_question: dict[UUID, tuple[PracticeQuestion, list[PracticeAttempt]]] = {}
    for question, attempt in rows:
        by_question.setdefault(question.id, (question, []))[1].append(attempt)
    now = datetime.now(UTC)
    due = [
        view
        for question, own in by_question.values()
        if (view := _student_view(question, own)).review_due_at is not None
        and view.review_due_at <= now
    ]
    due.sort(key=lambda v: v.review_due_at or now)
    return due[:10]


@router.post("/practice/{question_id}/reports", status_code=201)
def report_question(
    data: ReportCreate,
    question: PracticeQuestion = Depends(member_question),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ReportOut:
    service.require_student(db, user, question)
    recheck_student(db, user, question.class_id)
    if question.status != "published":
        # A retired question stays readable to students who tried it, but is not reportable.
        raise HTTPException(404)
    tried = db.scalar(
        select(PracticeAttempt.id)
        .where(PracticeAttempt.question_id == question.id, PracticeAttempt.student_id == user.id)
        .limit(1)
    )
    if tried is None:
        raise APIError(409, "not_attempted", "Hãy làm câu này trước khi báo lỗi.")
    report = PracticeReport(
        question_id=question.id,
        student_id=user.id,
        reason=data.reason,
        note=(data.note or "").strip() or None,
    )
    db.add(report)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise APIError(
            409, "report_exists", "Bạn đã báo lỗi câu này; giảng viên đang xem xét."
        ) from None
    notify_class_lecturers(
        db,
        question.class_id,
        "practice_reported",
        "practice",
        question.id,
        f"Báo lỗi câu luyện tập: {question.stem[:80]}",
        actor_id=user.id,
    )
    db.commit()
    return _report_out(db, report, question)


def _report_out(db: Session, report: PracticeReport, question: PracticeQuestion) -> ReportOut:
    name = db.scalar(select(User.full_name).where(User.id == report.student_id)) or ""
    return ReportOut(
        id=report.id,
        question_id=question.id,
        stem=question.stem,
        reason=report.reason,  # type: ignore[arg-type]
        note=report.note,
        student_name=name,
        created_at=report.created_at,
        resolved_at=report.resolved_at,
    )


@router.get("/classes/{class_id}/practice/reports")
def list_reports(
    include_resolved: bool = False,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
) -> list[ReportOut]:
    query = (
        select(PracticeReport, PracticeQuestion)
        .join(PracticeQuestion, PracticeQuestion.id == PracticeReport.question_id)
        .where(PracticeQuestion.class_id == classroom.id)
    )
    if not include_resolved:
        query = query.where(PracticeReport.resolved_at.is_(None))
    rows = db.execute(query.order_by(PracticeReport.created_at.desc())).all()
    return [_report_out(db, report, question) for report, question in rows]


@router.post("/practice-reports/{report_id}/resolve")
def resolve_report(
    report_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> ReportOut:
    report = db.get(PracticeReport, report_id)
    if report is None:
        raise HTTPException(404)
    question = service.lecturer_question(db, user, report.question_id)
    db.execute(
        select(Class.id).where(Class.id == question.class_id).with_for_update(key_share=True)
    )
    recheck_class_role(db, user, question.class_id)
    db.refresh(report)
    if report.resolved_at is None:
        report.resolved_at = datetime.now(UTC)
        report.resolved_by = user.id
    db.commit()
    return _report_out(db, report, question)


@router.delete("/practice/{question_id}", status_code=204)
def delete_question(
    question: PracticeQuestion = Depends(lecturer_question),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    service.delete_question(db, user, question)


@router.patch("/practice/{question_id}", response_model=LecturerQuestion)
def patch_question(
    data: QuestionPatch,
    question: PracticeQuestion = Depends(lecturer_question),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> LecturerQuestion:
    return service.lecturer_view(db, service.update_question(db, user, question, data))


@router.post("/practice/{question_id}/approve", response_model=LecturerQuestion)
def approve_question(
    question: PracticeQuestion = Depends(lecturer_question),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> LecturerQuestion:
    return service.lecturer_view(db, service.transition(db, user, question, "approve"))


@router.post("/practice/{question_id}/publish", response_model=LecturerQuestion)
def publish_question(
    question: PracticeQuestion = Depends(lecturer_question),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> LecturerQuestion:
    return service.lecturer_view(db, service.transition(db, user, question, "publish"))


@router.post("/practice/{question_id}/retire", response_model=LecturerQuestion)
def retire_question(
    question: PracticeQuestion = Depends(lecturer_question),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> LecturerQuestion:
    return service.lecturer_view(db, service.transition(db, user, question, "retire"))


@router.post("/practice/{question_id}/attempts")
def post_attempt(
    data: AttemptCreate,
    question: PracticeQuestion = Depends(member_question),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AttemptResult:
    return service.submit_attempt(db, user, question, data)


@router.get("/practice/{question_id}/attempts/me")
def own_attempts(
    question: PracticeQuestion = Depends(member_question),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AttemptHistory]:
    service.require_student(db, user, question)
    attempts = db.scalars(
        select(PracticeAttempt)
        .where(
            PracticeAttempt.question_id == question.id,
            PracticeAttempt.student_id == user.id,
        )
        .order_by(PracticeAttempt.submitted_at, PracticeAttempt.id)
    ).all()
    source = service.student_source(db, user, question)
    return [
        AttemptHistory(
            **service.attempt_result(a, source).model_dump(),
            response=a.response,
            question_snapshot=a.question_snapshot,
        )
        for a in attempts
    ]


@router.post("/classes/{class_id}/practice/generate", response_model=GenerateResponse)
def post_generate(
    data: GenerateRequest,
    request: Request,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLMClient = Depends(get_llm_client),
) -> GenerateResponse:
    if classroom.status != "open":
        raise HTTPException(404)
    questions, requested, skipped, model = generate_questions(
        db, user, classroom.id, data, llm, getattr(request.state, "request_id", "")
    )
    return GenerateResponse(
        created=[service.lecturer_view(db, q) for q in questions],
        requested=requested,
        skipped=skipped,
        model=model,
        prompt_version=PROMPT_VERSION_PRACTICE,
    )
