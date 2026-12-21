"""Reader notes and bookmarks, keyword search index (UX3)."""

import sqlalchemy as sa

from alembic import op

revision = "0012_notes"
down_revision = "0011_announcements_notifications"
branch_labels = None
depends_on = None


def _now(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "notes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("class_id", sa.Uuid(), nullable=False),
        sa.Column("material_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("page_index", sa.Integer(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=True),
        sa.Column("char_end", sa.Integer(), nullable=True),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("source_message_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("kind IN ('note', 'bookmark')", name="ck_notes_kind"),
        sa.CheckConstraint("page_index >= 0", name="ck_notes_page"),
        sa.CheckConstraint(
            "(char_start IS NULL) = (char_end IS NULL) AND (char_start IS NULL OR "
            "(char_start >= 0 AND char_end > char_start))",
            name="ck_notes_range",
        ),
        sa.CheckConstraint("char_length(quote) <= 1000", name="ck_notes_quote"),
        sa.CheckConstraint("char_length(body) <= 5000", name="ck_notes_body"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["class_id"], ["classes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["material_id"], ["materials.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["version_id"], ["material_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_message_id"], ["chat_messages.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notes_user_material", "notes", ["user_id", "material_id", "page_index"])
    op.create_index(
        "ux_notes_one_bookmark",
        "notes",
        ["user_id", "version_id", "page_index"],
        unique=True,
        postgresql_where=sa.text("kind = 'bookmark'"),
    )
    op.create_index(
        "ix_chunks_text_fts",
        "chunks",
        [sa.text("to_tsvector('simple'::regconfig, text)")],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_chunks_text_fts", table_name="chunks")
    op.drop_index("ux_notes_one_bookmark", table_name="notes")
    op.drop_index("ix_notes_user_material", table_name="notes")
    op.drop_table("notes")
