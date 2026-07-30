"""add novice trial and parent_children table

Revision ID: 0002_novice
Revises: 0001_initial
Create Date: 2026-04-20 00:00:00

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_novice"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN trial_started_at TIMESTAMP WITH TIME ZONE
    """
    )

def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_parent_children_child_id")
    op.execute("DROP INDEX IF EXISTS ix_parent_children_parent_id")

    op.execute("DROP TABLE IF EXISTS parent_children")

    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS trial_started_at")
