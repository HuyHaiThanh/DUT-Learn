"""Practice question reports (UX7)."""

import sqlalchemy as sa

from alembic import op

revision = "0016_practice_reports"
down_revision = "0015_assignment_files_comments"
branch_labels = None
depends_on = None


def _now(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "practice_reports",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "reason IN ('wrong_key', 'unclear', 'off_topic', 'other')",
            name="ck_practice_reports_reason",
        ),
        sa.CheckConstraint("char_length(note) <= 500", name="ck_practice_reports_note"),
        sa.ForeignKeyConstraint(["question_id"], ["practice_questions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_practice_reports_question", "practice_reports", ["question_id"])
    op.create_index(
        "ux_practice_reports_open",
        "practice_reports",
        ["question_id", "student_id"],
        unique=True,
        postgresql_where=sa.text("resolved_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ux_practice_reports_open", table_name="practice_reports")
    op.drop_index("ix_practice_reports_question", table_name="practice_reports")
    op.drop_table("practice_reports")
