from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.questions.models import QuestionStatus, Visibility


def _strip(value: str | None) -> str | None:
    return value.strip() if isinstance(value, str) else value


class QuestionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=5000)
    visibility: Visibility = "private"
    anonymous: bool = False
    version_id: UUID | None = None
    page_index: int | None = Field(default=None, ge=0)
    quote: str | None = Field(default=None, max_length=1000)
    # "Đính kèm câu trả lời của trợ giảng": an assistant message of my own session.
    tutor_message_id: UUID | None = None

    _clean = field_validator("title", "body", "quote")(_strip)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        if not value:
            raise ValueError("title is required")
        return value


class QuestionUpdate(BaseModel):
    # Author, before any reply:
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=5000)
    # Lecturer:
    status: QuestionStatus | None = None
    pinned: bool | None = None
    hidden: bool | None = None

    _clean = field_validator("title", "body")(_strip)


class ReplyCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5000)

    _clean = field_validator("body")(_strip)

    @field_validator("body")
    @classmethod
    def _body(cls, value: str) -> str:
        if not value:
            raise ValueError("body is required")
        return value


class SnapshotSource(BaseModel):
    # Only while the viewer can read the source; otherwise all None and available=False.
    version_id: UUID | None
    material_title: str | None
    page_index: int | None
    page_label: str | None
    available: bool


class TutorSnapshot(BaseModel):
    # None when one of its sources is no longer readable by the viewer (same rule as history).
    content: str | None
    sources: list[SnapshotSource]


class ReplyOut(BaseModel):
    id: UUID
    author_name: str
    by_lecturer: bool
    mine: bool
    body: str
    is_endorsed: bool
    created_at: datetime


class QuestionSummary(BaseModel):
    id: UUID
    class_id: UUID
    title: str
    status: QuestionStatus
    visibility: Visibility
    anonymous: bool
    pinned: bool
    hidden: bool
    author_name: str
    mine: bool
    material_id: UUID | None
    material_title: str | None
    page_index: int | None
    votes: int
    voted: bool
    reply_count: int
    created_at: datetime
    answered_at: datetime | None


class QuestionDetail(QuestionSummary):
    body: str
    quote: str | None
    version_id: UUID | None
    source_available: bool
    tutor_snapshot: TutorSnapshot | None
    replies: list[ReplyOut]
    viewer: Literal["lecturer", "author", "student"]
