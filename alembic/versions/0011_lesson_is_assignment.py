"""mark ad-hoc lessons created just to hold a subject-only assignment

Revision ID: 0011_lesson_is_assignment
Revises: 0010_curriculum_materials
Create Date: 2026-07-17
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_lesson_is_assignment"
down_revision = "0010_curriculum_materials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lessons",
        sa.Column("is_assignment", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    op.drop_column("lessons", "is_assignment")
