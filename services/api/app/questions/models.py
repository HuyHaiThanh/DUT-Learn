"""UX5: questions to the lecturer and class Q&A."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import Record
from app.db import Base

Visibility = Literal["private", "class"]
QuestionStatus = Literal["open", "answered", "resolved"]


class ClassQuestion(Record, Base):
    __tablename__ = "class_questions"
    __table_args__ = (
        CheckConstraint("visibility IN ('private', 'class')", name="ck_class_questions_visibility"),
        CheckConstraint(
            "status IN ('open', 'answered', 'resolved')", name="ck_class_questions_status"
        ),
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="ck_class_questions_title"),
        CheckConstraint("char_length(body) <= 5000", name="ck_class_questions_body"),
        CheckConstraint("char_length(quote) <= 1000", name="ck_class_questions_quote"),
        Index("ix_class_questions_class_created", "class_id", "created_at"),
    )
    class_id: Mapped[UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    author_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, server_default="")
    visibility: Mapped[Visibility] = mapped_column(Text, server_default="private")
    anonymous: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    material_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("materials.id", ondelete="SET NULL")
    )
    version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("material_versions.id", ondelete="SET NULL")
    )
    page_index: Mapped[int | None]
    quote: Mapped[str | None] = mapped_column(Text)
    tutor_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[QuestionStatus] = mapped_column(Text, server_default="open")
    pinned: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    hidden: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QuestionReply(Record, Base):
    __tablename__ = "class_question_replies"
    __table_args__ = (
        CheckConstraint("char_length(body) BETWEEN 1 AND 5000", name="ck_question_replies_body"),
        Index("ix_question_replies_question_created", "question_id", "created_at"),
    )
    question_id: Mapped[UUID] = mapped_column(ForeignKey("class_questions.id", ondelete="CASCADE"))
    author_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    is_endorsed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class QuestionVote(Record, Base):
    __tablename__ = "class_question_votes"
    __table_args__ = (UniqueConstraint("question_id", "user_id", name="uq_question_votes"),)
    question_id: Mapped[UUID] = mapped_column(ForeignKey("class_questions.id", ondelete="CASCADE"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
