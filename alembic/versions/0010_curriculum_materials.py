"""curriculum topic materials (files/links) as JSON column

Revision ID: 0010_curriculum_materials
Revises: 0009_teacher_attachments
Create Date: 2026-07-17
"""
from alembic import op
import sqlalchemy as sa

revision = "0010_curriculum_materials"
down_revision = "0009_teacher_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "curriculum_topics",
        sa.Column("materials", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("curriculum_topics", "materials")
