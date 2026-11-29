"""Preserve the requester's class role on both messages of each tutor turn."""

import sqlalchemy as sa

from alembic import op

revision = "0007_chat_message_asker_role"
down_revision = "0006_assignments_practice_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("asker_role", sa.Text(), nullable=True))
    op.execute(
        sa.text("""
        UPDATE chat_messages AS message
        SET asker_role = COALESCE((
            SELECT member.role
            FROM chat_sessions AS session
            JOIN class_members AS member
              ON member.class_id = session.class_id AND member.user_id = session.user_id
            WHERE session.id = message.session_id
        ), 'lecturer')
    """)
    )
    op.alter_column("chat_messages", "asker_role", nullable=False)
    op.create_check_constraint(
        "ck_chat_asker_role", "chat_messages", "asker_role IN ('lecturer', 'student')"
    )


def downgrade() -> None:
    op.drop_column("chat_messages", "asker_role")
