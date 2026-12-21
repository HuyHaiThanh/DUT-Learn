from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ingest.formats import SourceFormat
from app.materials.models import MaterialKind, VersionStatus, Visibility


class StudentMaterial(BaseModel):
    id: UUID
    title: str
    lesson_id: UUID | None
    kind: MaterialKind
    active_version_id: UUID | None
    page_count: int | None
    source_note: str | None
    license_note: str | None
    # RV88: type of the uploaded file (slides, code...), not the reader's pdf/text kind.
    source_format: SourceFormat | None = None
    # UX2: the student's own reading state; never another student's.
    published_at: datetime | None = None
    opened: bool = False
    last_page: int | None = None


class VersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    version_no: int
    status: VersionStatus
    created_at: datetime
    size_bytes: int | None
    error: str | None


class VersionDetail(VersionSummary):
    material_id: UUID
    original_filename: str | None
    checksum_sha256: str
    page_count: int | None
    quality_report: dict[str, Any] | None
    created_by: UUID


class LecturerMaterial(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    class_id: UUID
    title: str
    lesson_id: UUID | None
    kind: MaterialKind
    visibility: Visibility
    active_version_id: UUID | None
    source_note: str | None
    license_note: str | None
    versions: list[VersionSummary] = []
    # Pages of the published (active) version, which AI question drafts are made from.
    page_count: int | None = None
    quality_report: dict[str, Any] | None = None
    has_published_versions: bool = False
    # RV88: of the published version, else of the latest upload.
    source_format: SourceFormat | None = None
    published_at: datetime | None = None


class UploadResult(BaseModel):
    material: LecturerMaterial
    version: VersionDetail


class MaterialUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    visibility: Visibility | None = None
    lesson_id: UUID | None = None

    @field_validator("title", "visibility", mode="before")
    @classmethod
    def nonempty(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError("Giá trị không được để trống.")
        return value.strip() if isinstance(value, str) else value


class PageChunk(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    ordinal: int
    kind: str
    char_start: int
    char_end: int


class OutlineItem(BaseModel):
    level: int
    title: str
    page_index: int
    # Last page before the next heading of the same or a higher level (inclusive).
    page_end: int


class Outline(BaseModel):
    entries: list[OutlineItem]


class PageText(BaseModel):
    page_index: int
    page_label: str
    text: str
    chunks: list[PageChunk]
