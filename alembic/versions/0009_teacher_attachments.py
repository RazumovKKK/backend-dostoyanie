"""track uploader on submission attachments (teacher voice/file notes)

Revision ID: 0009_teacher_attachments
Revises: 0008_homework_folders
Create Date: 2026-07-08
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_teacher_attachments"
down_revision = "0008_homework_folders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "submission_attachments",
        sa.Column("uploaded_by_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_submission_attachment_uploaded_by", "submission_attachments",
        "users", ["uploaded_by_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_submission_attachment_uploaded_by", "submission_attachments", type_="foreignkey")
    op.drop_column("submission_attachments", "uploaded_by_id")
