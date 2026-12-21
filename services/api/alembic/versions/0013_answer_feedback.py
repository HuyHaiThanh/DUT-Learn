"""Answer feedback on tutor messages (UX4)."""

import sqlalchemy as sa

from alembic import op

revision = "0013_answer_feedback"
down_revision = "0012_notes"
branch_labels = None
depends_on = None


def _now(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "answer_feedback",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("rating", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.CheckConstraint("rating IN ('helpful', 'wrong')", name="ck_answer_feedback_rating"),
        sa.CheckConstraint(
            "reason IS NULL OR reason IN ('incorrect', 'not_in_source', 'unclear', 'other')",
            name="ck_answer_feedback_reason",
        ),
        sa.CheckConstraint("char_length(note) <= 500", name="ck_answer_feedback_note"),
        sa.ForeignKeyConstraint(["message_id"], ["chat_messages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_id", "user_id", name="uq_answer_feedback_message_user"),
    )


def downgrade() -> None:
    op.drop_table("answer_feedback")
