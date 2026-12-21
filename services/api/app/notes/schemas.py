from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.notes.models import NoteKind


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


class NoteCreate(BaseModel):
    version_id: UUID
    page_index: int = Field(ge=0, strict=True)
    kind: NoteKind = "note"
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=1)
    quote: str | None = Field(default=None, max_length=1000)
    body: str | None = Field(default=None, max_length=5000)
    # UX4: "Lưu vào ghi chú" from a tutor answer of my own.
    source_message_id: UUID | None = None

    _strip = field_validator("quote", "body")(_clean)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.char_start is None) != (self.char_end is None):
            raise ValueError("char_start and char_end go together")
        if self.char_start is not None and self.char_end is not None:
            if self.char_end <= self.char_start:
                raise ValueError("char_end must follow char_start")
        if self.kind == "note" and not (self.body or self.quote):
            raise ValueError("a note needs text")
        if self.kind == "bookmark" and (self.body or self.quote or self.char_start is not None):
            raise ValueError("a bookmark marks a page only")
        return self


class NoteUpdate(BaseModel):
    # Required: an empty PATCH must not clear the note by accident.
    body: str | None = Field(max_length=5000)

    _strip = field_validator("body")(_clean)


class NoteOut(BaseModel):
    id: UUID
    class_id: UUID
    material_id: UUID
    version_id: UUID
    material_title: str | None
    page_index: int
    char_start: int | None
    char_end: int | None
    quote: str | None
    body: str | None
    kind: NoteKind
    available: bool
    created_at: datetime
    updated_at: datetime
