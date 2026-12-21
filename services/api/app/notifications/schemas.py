from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.notifications.models import NotificationType


class AnnouncementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=5000)
    pinned: bool = False

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Tiêu đề không được để trống.")
        return value


class AnnouncementUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=5000)
    pinned: bool | None = None

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Tiêu đề không được để trống.")
        return value


class AnnouncementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    class_id: UUID
    title: str
    body: str
    pinned: bool
    created_at: datetime
    updated_at: datetime
    author_name: str


class Target(BaseModel):
    """Where a notification leads, checked against the reader's access when it is read."""

    kind: Literal["material", "assignment", "class", "question", "practice"]
    class_id: UUID
    id: UUID
    version_id: UUID | None = None


class NotificationOut(BaseModel):
    id: str
    type: NotificationType | Literal["due_soon"]
    class_id: UUID
    class_code: str
    title: str
    created_at: datetime
    read_at: datetime | None
    target: Target | None


class NotificationList(BaseModel):
    items: list[NotificationOut]
    due_soon: list[NotificationOut]
    unread_count: int


class MarkRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[UUID] = Field(default_factory=list, max_length=100)
    all: bool = False
