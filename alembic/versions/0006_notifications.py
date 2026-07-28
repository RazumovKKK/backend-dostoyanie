"""notifications: in-app bell feed

Revision ID: 0006_notifications
Revises: 0005_academic
Create Date: 2026-07-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_notifications"
down_revision = "0005_academic"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("link", sa.String(length=255), nullable=True),
        sa.Column("dedup_key", sa.String(length=64), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("emailed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(op.f("ix_notifications_user_id"), "notifications", ["user_id"])
    op.create_index("ix_notification_user_unread", "notifications", ["user_id", "is_read"])
    op.create_index("ix_notification_dedup", "notifications", ["user_id", "type", "dedup_key"])


def downgrade() -> None:
    op.drop_table("notifications")