"""Chunk context headers (RG1): outline section path and a second embedding.

The existing embedding column is kept unchanged so every retrieval configuration
can still run on the same chunks; embedding_ctx embeds the section header + text.
"""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0010_chunk_context"
down_revision = "0009_learning_event_dedup_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chunks", sa.Column("section_path", sa.Text(), nullable=True))
    op.add_column("chunks", sa.Column("embedding_ctx", Vector(384), nullable=True))


def downgrade() -> None:
    op.drop_column("chunks", "embedding_ctx")
    op.drop_column("chunks", "section_path")
