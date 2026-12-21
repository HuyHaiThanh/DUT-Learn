"""UX3: personal notes and page bookmarks in the reader."""

from typing import Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import Record
from app.db import Base

NoteKind = Literal["note", "bookmark"]


class Note(Record, Base):
    __tablename__ = "notes"
    __table_args__ = (
        CheckConstraint("kind IN ('note', 'bookmark')", name="ck_notes_kind"),
        CheckConstraint("page_index >= 0", name="ck_notes_page"),
        CheckConstraint(
            "(char_start IS NULL) = (char_end IS NULL) AND (char_start IS NULL OR "
            "(char_start >= 0 AND char_end > char_start))",
            name="ck_notes_range",
        ),
        CheckConstraint("char_length(quote) <= 1000", name="ck_notes_quote"),
        CheckConstraint("char_length(body) <= 5000", name="ck_notes_body"),
        Index("ix_notes_user_material", "user_id", "material_id", "page_index"),
        # One bookmark per page: a double click must not make two.
        Index(
            "ux_notes_one_bookmark",
            "user_id",
            "version_id",
            "page_index",
            unique=True,
            postgresql_where=text("kind = 'bookmark'"),
        ),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    class_id: Mapped[UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id", ondelete="CASCADE"))
    version_id: Mapped[UUID] = mapped_column(ForeignKey("material_versions.id", ondelete="CASCADE"))
    page_index: Mapped[int]
    char_start: Mapped[int | None]
    char_end: Mapped[int | None]
    quote: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[NoteKind] = mapped_column(Text)
    source_message_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="SET NULL")
    )
