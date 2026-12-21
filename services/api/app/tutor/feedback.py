"""UX4: answer feedback. The asker rates their own answers; lecturers see only counts."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import ColumnElement, Date, cast, func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.models import Class
from app.db import get_db
from app.deps import require_class_lecturer, require_user
from app.tutor.models import AnswerFeedback, ChatMessage, ChatSession
from app.tutor.service import owned_session

router = APIRouter(prefix="/api", tags=["tutor"])

Reason = Literal["incorrect", "not_in_source", "unclear", "other"]


class FeedbackInput(BaseModel):
    rating: Literal["helpful", "wrong"]
    reason: Reason | None = None
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None


class FeedbackOut(BaseModel):
    rating: Literal["helpful", "wrong"]
    reason: Reason | None


def _own_answer(db: Session, user: User, message_id: UUID) -> ChatMessage:
    message = db.get(ChatMessage, message_id)
    if message is None or message.role != "assistant":
        raise HTTPException(404)
    # Same ownership rule as reading the history: my session, a class I can still use.
    owned_session(db, user, message.session_id)
    return message


@router.put("/tutor/messages/{message_id}/feedback", response_model=FeedbackOut)
def put_feedback(
    message_id: UUID,
    data: FeedbackInput,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> FeedbackOut:
    message = _own_answer(db, user, message_id)
    # A reason only qualifies a "wrong" rating.
    reason = data.reason if data.rating == "wrong" else None
    note = data.note if data.rating == "wrong" else None
    db.execute(
        insert(AnswerFeedback)
        .values(
            message_id=message.id, user_id=user.id, rating=data.rating, reason=reason, note=note
        )
        .on_conflict_do_update(
            constraint="uq_answer_feedback_message_user",
            set_={"rating": data.rating, "reason": reason, "note": note, "updated_at": func.now()},
        )
    )
    db.commit()
    return FeedbackOut(rating=data.rating, reason=reason)


@router.delete("/tutor/messages/{message_id}/feedback", status_code=204)
def delete_feedback(
    message_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> Response:
    message = _own_answer(db, user, message_id)
    feedback = db.scalar(
        select(AnswerFeedback).where(
            AnswerFeedback.message_id == message.id, AnswerFeedback.user_id == user.id
        )
    )
    if feedback is not None:
        db.delete(feedback)
        db.commit()
    return Response(status_code=204)


class WeekStats(BaseModel):
    week_start: date
    questions: int
    insufficient: int
    helpful: int
    wrong: int


class FeedbackStats(BaseModel):
    questions: int
    insufficient: int
    insufficient_rate: float | None
    helpful: int
    wrong: int
    wrong_by_reason: dict[str, int]
    weeks: list[WeekStats]


def _week(column: ColumnElement[datetime]) -> ColumnElement[date]:
    """Monday of the week, in Vietnam time."""
    local = func.timezone(literal_column("'Asia/Ho_Chi_Minh'"), column)
    return cast(func.date_trunc("week", local), Date).label("week")


@router.get("/classes/{class_id}/tutor-feedback", response_model=FeedbackStats)
def class_feedback(
    response: Response,
    classroom: Class = Depends(require_class_lecturer),
    db: Session = Depends(get_db),
) -> FeedbackStats:
    """Counts only: no question, answer, name or id of an asker leaves this endpoint."""
    response.headers["Cache-Control"] = "private, no-store"
    student_messages = (
        select(ChatMessage)
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(ChatSession.class_id == classroom.id, ChatMessage.asker_role == "student")
        .subquery()
    )
    rows = db.execute(
        select(
            _week(student_messages.c.created_at),
            func.count().filter(student_messages.c.role == "user"),
            func.count().filter(
                student_messages.c.role == "assistant",
                student_messages.c.status == "insufficient_evidence",
            ),
        ).group_by("week")
    ).all()
    ratings = db.execute(
        select(
            _week(student_messages.c.created_at),
            AnswerFeedback.rating,
            AnswerFeedback.reason,
            func.count(),
        )
        .join(student_messages, student_messages.c.id == AnswerFeedback.message_id)
        .group_by("week", AnswerFeedback.rating, AnswerFeedback.reason)
    ).all()
    weeks: dict[date, WeekStats] = {}
    for day, questions, insufficient in rows:
        weeks[day] = WeekStats(
            week_start=day, questions=questions, insufficient=insufficient, helpful=0, wrong=0
        )
    reasons: dict[str, int] = {}
    for day, rating, reason, count in ratings:
        stats = weeks.setdefault(
            day, WeekStats(week_start=day, questions=0, insufficient=0, helpful=0, wrong=0)
        )
        if rating == "helpful":
            stats.helpful += count
        else:
            stats.wrong += count
            key = reason or "unspecified"
            reasons[key] = reasons.get(key, 0) + count
    ordered = sorted(weeks.values(), key=lambda w: w.week_start)
    questions = sum(w.questions for w in ordered)
    insufficient = sum(w.insufficient for w in ordered)
    answers = db.scalar(
        select(func.count()).where(
            student_messages.c.role == "assistant",
            student_messages.c.status.in_(["ok", "insufficient_evidence"]),
        )
    )
    return FeedbackStats(
        questions=questions,
        insufficient=insufficient,
        insufficient_rate=round(insufficient / answers, 3) if answers else None,
        helpful=sum(w.helpful for w in ordered),
        wrong=sum(w.wrong for w in ordered),
        wrong_by_reason=reasons,
        weeks=ordered,
    )
