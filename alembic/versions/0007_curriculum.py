"""curriculum topics tree

Revision ID: 0007_curriculum
Revises: 0006_notifications
Create Date: 2026-07-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_curriculum"
down_revision = "0006_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "curriculum_topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("quarter_id", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["quarter_id"], ["academic_periods.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_id"], ["curriculum_topics.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_topic_subject_quarter", "curriculum_topics", ["subject_id", "quarter_id"])
    op.create_index("ix_topic_parent", "curriculum_topics", ["parent_id"])
    op.create_index(op.f("ix_curriculum_topics_subject_id"), "curriculum_topics", ["subject_id"])
    op.create_index(op.f("ix_curriculum_topics_quarter_id"), "curriculum_topics", ["quarter_id"])


def downgrade() -> None:
    op.drop_table("curriculum_topics")