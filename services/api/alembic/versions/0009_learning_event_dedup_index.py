"""Index the learning-event dedup lookup (user, type, ref, time)."""

from alembic import op

revision = "0009_learning_event_dedup_index"
down_revision = "0008_chat_message_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_learning_events_dedup",
        "learning_events",
        ["user_id", "type", "ref_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_learning_events_dedup", table_name="learning_events")
