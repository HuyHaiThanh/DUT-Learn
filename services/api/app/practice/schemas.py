from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Stem = Annotated[str, Field(min_length=1, max_length=5000)]
Option = Annotated[str, Field(min_length=1, max_length=1000)]
Options = Annotated[list[Option], Field(min_length=2, max_length=6)]


class QuestionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["mcq", "short"]
    stem: Stem
    options: Options | None = None
    answer_key: Stem
    explanation: str = Field(default="", max_length=5000)
    lesson_id: UUID | None = None

    @model_validator(mode="after")
    def validate_answer(self) -> Self:
        if not self.stem.strip() or not self.answer_key.strip():
            raise ValueError("Question and answer must not be blank")
        if self.kind == "mcq":
            if (
                self.options is None
                or len({s.strip() for s in self.options}) != len(self.options)
                or any(not s.strip() for s in self.options)
            ):
                raise ValueError("MCQ options must be distinct and nonblank")
            if self.answer_key not in {str(i) for i in range(len(self.options))}:
                raise ValueError("Invalid answer index")
        elif self.options is not None:
            raise ValueError("Short questions must have null options")
        return self


class QuestionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["mcq", "short"] | None = None
    stem: Stem | None = None
    options: Options | None = None
    answer_key: Stem | None = None
    explanation: Annotated[str, Field(max_length=5000)] | None = None
    lesson_id: UUID | None = None


class QuestionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    lesson_id: UUID | None
    kind: Literal["mcq", "short"]
    stem: str
    options: list[str] | None


class QuestionSource(BaseModel):
    material_id: UUID
    material_title: str
    version_id: UUID
    page_index: int
    page_label: str | None
    is_current: bool


class LecturerQuestion(QuestionView):
    answer_key: str
    explanation: str
    origin: Literal["ai", "lecturer"]
    status: Literal["draft", "approved", "published", "retired"]
    supersedes_id: UUID | None
    source: QuestionSource | None = None


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_id: UUID
    page_from: int = Field(ge=1, strict=True)
    page_to: int = Field(ge=1, strict=True)
    count: int = Field(ge=1, le=5, strict=True)

    @model_validator(mode="after")
    def validate_pages(self) -> Self:
        if not 0 <= self.page_to - self.page_from <= 29:
            raise ValueError("Select between one and thirty consecutive pages")
        return self


class GenerateResponse(BaseModel):
    created: list[LecturerQuestion]
    requested: int
    skipped: int
    model: str
    prompt_version: Literal["practice-v2"]


class LastAttempt(BaseModel):
    is_correct: bool | None
    submitted_at: datetime


class StudentQuestion(QuestionView):
    my_attempts: int
    my_last_correct: bool | None
    # UX7: the caller's own latest attempt and review date (never anyone else's).
    my_last: LastAttempt | None = None
    review_due_at: datetime | None = None


ReportReason = Literal["wrong_key", "unclear", "off_topic", "other"]


class ReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: ReportReason
    note: str | None = Field(default=None, max_length=500)


class ReportOut(BaseModel):
    id: UUID
    question_id: UUID
    stem: str
    reason: ReportReason
    note: str | None
    student_name: str
    created_at: datetime
    resolved_at: datetime | None


class AttemptCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    response: Stem
    idempotency_key: str = Field(min_length=8, max_length=100)


class PracticeSource(BaseModel):
    """The passage an AI-drafted question came from, for the student who answered it (RV45)."""

    version_id: UUID
    material_title: str
    page_index: int
    page_label: str | None
    char_start: int
    char_end: int


class AttemptResult(BaseModel):
    attempt_id: UUID
    is_correct: bool | None
    answer_key: str
    explanation: str
    submitted_at: datetime
    # Only when the student may open that version now (I2/I3): otherwise null.
    source: PracticeSource | None = None


class AttemptHistory(AttemptResult):
    response: str
    question_snapshot: dict[str, object]
