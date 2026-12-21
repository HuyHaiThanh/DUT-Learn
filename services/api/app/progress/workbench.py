"""UX8: what a lecturer has to handle in one class, and a summary of the last 7 days.

Only counts and titles of the class's own items; no student answer text, no tutor
question text (the AI card shows a rate and per-material counts only).
"""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.assignments.models import Assignment, GradeRevision, Submission, SubmissionVersion
from app.courses.models import ClassMember
from app.materials.models import Material, MaterialVersion
from app.practice.models import PracticeQuestion, PracticeReport
from app.progress.models import LearningEvent
from app.questions.models import ClassQuestion
from app.tutor.feedback import MIN_RATERS
from app.tutor.models import AnswerFeedback, ChatMessage, ChatSession

WEEK = timedelta(days=7)


class UngradedItem(BaseModel):
    assignment_id: UUID
    title: str
    count: int


class MaterialItem(BaseModel):
    material_id: UUID
    title: str
    status: Literal["ready", "failed"]


class MaterialGap(BaseModel):
    material_id: UUID | None
    title: str
    count: int


class Week(BaseModel):
    active_students: int
    students: int
    tutor_questions: int
    insufficient: int
    answered: int
    wrong_feedback: int | None  # None below MIN_RATERS distinct raters (UX4)


class Workbench(BaseModel):
    ungraded: list[UngradedItem]
    open_questions: int
    ai_drafts: int
    open_reports: int
    materials: list[MaterialItem]
    week: Week
    gaps: list[MaterialGap]


def build(db: Session, class_id: UUID) -> Workbench:
    since = datetime.now(UTC) - WEEK
    latest_version = (
        select(
            SubmissionVersion.submission_id,
            func.max(SubmissionVersion.version_no).label("version_no"),
        )
        .group_by(SubmissionVersion.submission_id)
        .subquery()
    )
    published = (
        select(GradeRevision.id)
        .where(
            GradeRevision.submission_version_id == SubmissionVersion.id,
            GradeRevision.status == "published",
        )
        .exists()
    )
    ungraded = [
        UngradedItem(assignment_id=assignment_id, title=title, count=count)
        for assignment_id, title, count in db.execute(
            select(Assignment.id, Assignment.title, func.count(Submission.id))
            .join(Submission, Submission.assignment_id == Assignment.id)
            .join(latest_version, latest_version.c.submission_id == Submission.id)
            .join(
                SubmissionVersion,
                and_(
                    SubmissionVersion.submission_id == Submission.id,
                    SubmissionVersion.version_no == latest_version.c.version_no,
                ),
            )
            # Only current students count: a removed student's work is not a pending task.
            .join(
                ClassMember,
                and_(
                    ClassMember.class_id == Assignment.class_id,
                    ClassMember.user_id == Submission.student_id,
                    ClassMember.role == "student",
                ),
            )
            .where(
                Assignment.class_id == class_id,
                Assignment.status.in_(["published", "closed"]),
                ~published,
            )
            .group_by(Assignment.id, Assignment.title, Assignment.due_at)
            .order_by(Assignment.due_at.nulls_last(), Assignment.title)
        )
    ]
    open_questions = db.scalar(
        select(func.count(ClassQuestion.id)).where(
            ClassQuestion.class_id == class_id,
            ClassQuestion.status == "open",
            ClassQuestion.hidden.is_(False),
        )
    )
    ai_drafts = db.scalar(
        select(func.count(PracticeQuestion.id)).where(
            PracticeQuestion.class_id == class_id,
            PracticeQuestion.origin == "ai",
            PracticeQuestion.status == "draft",
        )
    )
    open_reports = db.scalar(
        select(func.count(PracticeReport.id))
        .join(PracticeQuestion, PracticeQuestion.id == PracticeReport.question_id)
        .where(PracticeQuestion.class_id == class_id, PracticeReport.resolved_at.is_(None))
    )
    newest = (
        select(MaterialVersion.material_id, func.max(MaterialVersion.version_no).label("no"))
        .group_by(MaterialVersion.material_id)
        .subquery()
    )
    materials = [
        MaterialItem(
            material_id=material_id, title=title, status="failed" if status == "failed" else "ready"
        )
        for material_id, title, status in db.execute(
            select(Material.id, Material.title, MaterialVersion.status)
            .join(newest, newest.c.material_id == Material.id)
            .join(
                MaterialVersion,
                and_(
                    MaterialVersion.material_id == Material.id,
                    MaterialVersion.version_no == newest.c.no,
                ),
            )
            .where(Material.class_id == class_id, MaterialVersion.status.in_(["ready", "failed"]))
            .order_by(Material.title)
        )
    ]
    students = set(
        db.scalars(
            select(ClassMember.user_id).where(
                ClassMember.class_id == class_id, ClassMember.role == "student"
            )
        )
    )
    active = set(
        db.scalars(
            select(LearningEvent.user_id)
            .where(LearningEvent.class_id == class_id, LearningEvent.occurred_at >= since)
            .distinct()
        )
    )
    answers = (
        select(ChatMessage.id, ChatMessage.status, ChatSession.material_id)
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(
            ChatSession.class_id == class_id,
            ChatMessage.role == "assistant",
            ChatMessage.asker_role == "student",
            ChatMessage.status.in_(["ok", "insufficient_evidence"]),
            ChatMessage.created_at >= since,
        )
    )
    rows = db.execute(answers).all()
    insufficient = [r for r in rows if r.status == "insufficient_evidence"]
    # Same rule as UX4 tutor-feedback: below MIN_RATERS distinct raters the count is
    # withheld, so a lecturer cannot tell how one student rated.
    wrong, raters = db.execute(
        select(
            func.count(AnswerFeedback.id).filter(AnswerFeedback.rating == "wrong"),
            func.count(func.distinct(AnswerFeedback.user_id)),
        )
        .join(ChatMessage, ChatMessage.id == AnswerFeedback.message_id)
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(
            ChatSession.class_id == class_id,
            ChatMessage.asker_role == "student",
            AnswerFeedback.created_at >= since,
        )
    ).one()
    counts: dict[UUID | None, int] = {}
    for r in insufficient:
        counts[r.material_id] = counts.get(r.material_id, 0) + 1
    titles = dict(
        db.execute(
            select(Material.id, Material.title).where(
                Material.class_id == class_id,
                Material.id.in_([m for m in counts if m is not None]),
            )
        ).all()
    )
    gaps = sorted(
        (
            MaterialGap(
                material_id=m if m in titles else None,
                title=titles.get(m, "Không gắn học liệu") if m else "Không gắn học liệu",
                count=c,
            )
            for m, c in counts.items()
        ),
        key=lambda g: -g.count,
    )[:5]
    return Workbench(
        ungraded=ungraded,
        open_questions=open_questions or 0,
        ai_drafts=ai_drafts or 0,
        open_reports=open_reports or 0,
        materials=materials,
        week=Week(
            active_students=len(active & students),
            students=len(students),
            tutor_questions=len(rows),
            insufficient=len(insufficient),
            answered=len(rows) - len(insufficient),
            wrong_feedback=(wrong or 0) if (raters or 0) >= MIN_RATERS else None,
        ),
        gaps=gaps,
    )
