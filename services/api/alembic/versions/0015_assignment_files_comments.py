"""Assignment and submission files, submission comments (UX6)."""

import sqlalchemy as sa

from alembic import op

revision = "0015_assignment_files_comments"
down_revision = "0014_class_questions"
branch_labels = None
depends_on = None


def _record() -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def _file_columns() -> list[sa.Column[object]]:
    return [
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum_sha256", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "assignment_files",
        *_record(),
        *_file_columns(),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("size_bytes BETWEEN 0 AND 10485760", name="ck_assignment_files_size"),
        sa.ForeignKeyConstraint(["assignment_id"], ["assignments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_assignment_files_assignment", "assignment_files", ["assignment_id"])
    op.create_table(
        "submission_files",
        *_record(),
        *_file_columns(),
        sa.Column("submission_version_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("size_bytes BETWEEN 0 AND 10485760", name="ck_submission_files_size"),
        sa.ForeignKeyConstraint(
            ["submission_version_id"], ["submission_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_submission_files_version", "submission_files", ["submission_version_id"])
    op.create_table(
        "submission_comments",
        *_record(),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "char_length(body) BETWEEN 1 AND 2000", name="ck_submission_comments_body"
        ),
        sa.ForeignKeyConstraint(["submission_id"], ["submissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_submission_comments_submission",
        "submission_comments",
        ["submission_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_submission_comments_submission", table_name="submission_comments")
    op.drop_table("submission_comments")
    op.drop_index("ix_submission_files_version", table_name="submission_files")
    op.drop_table("submission_files")
    op.drop_index("ix_assignment_files_assignment", table_name="assignment_files")
    op.drop_table("assignment_files")
