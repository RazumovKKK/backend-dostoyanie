"""add novice trial and parent_children table

Revision ID: 0002_novice
Revises: 0001_initial
Create Date: 2026-04-20 00:00:00

"""

from typing import Sequence, Union

from alembic import op

revision: str = "0002_novice"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add trial_started_at column to users table
    op.execute(
        """
        ALTER TABLE users 
        ADD COLUMN trial_started_at TIMESTAMP WITH TIME ZONE
    """
    )

    # Create parent_children many-to-many link table
    # op.execute(
    #     """
    #     CREATE TABLE parent_children (
    #         id SERIAL PRIMARY KEY,
    #         parent_id INTEGER NOT NULL,
    #         child_id INTEGER NOT NULL,
    #         linked_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    #         CONSTRAINT uq_parent_child UNIQUE (parent_id, child_id),
    #         CONSTRAINT fk_parent_children_parent FOREIGN KEY (parent_id)
    #             REFERENCES users(id) ON DELETE CASCADE,
    #         CONSTRAINT fk_parent_children_child FOREIGN KEY (child_id)
    #             REFERENCES users(id) ON DELETE CASCADE
    #     )
    # """
    # )

    # # Create indexes
    # op.execute(
    #     """
    #     CREATE INDEX ix_parent_children_parent_id
    #     ON parent_children(parent_id)
    # """
    # )

    # op.execute(
    #     """
    #     CREATE INDEX ix_parent_children_child_id
    #     ON parent_children(child_id)
    # """
    # )


def downgrade() -> None:
    # Drop indexes
    op.execute("DROP INDEX IF EXISTS ix_parent_children_child_id")
    op.execute("DROP INDEX IF EXISTS ix_parent_children_parent_id")

    # Drop table
    op.execute("DROP TABLE IF EXISTS parent_children")

    # Drop column
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS trial_started_at")
