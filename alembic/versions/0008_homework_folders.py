"""homework/classwork folders: category, multi-file attachments, visibility locks

Revision ID: 0008_homework_folders
Revises: 0007_curriculum
Create Date: 2026-07-08
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_homework_folders"
down_revision = "0007_curriculum"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── homework: category + relax "one per lesson" to "one per (lesson, category)" ──
    op.add_column(
        "homework",
        sa.Column("category", sa.String(length=32), nullable=False, server_default="homework"),
    )

    # The old UNIQUE(lesson_id) was declared inline (`unique=True`) in
    # 0003_schedule.py, so Postgres auto-named it — don't hardcode the
    # guessed name, look it up so this migration can't stall a deploy over
    # a naming mismatch.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for uc in inspector.get_unique_constraints("homework"):
        if uc["column_names"] == ["lesson_id"]:
            op.drop_constraint(uc["name"], "homework", type_="unique")
            break

    op.create_unique_constraint(
        "uq_homework_lesson_category", "homework", ["lesson_id", "category"]
    )

    # ── homework_materials: allow real uploads alongside pasted links ──
    op.alter_column(
        "homework_materials", "url",
        existing_type=sa.String(length=512), nullable=True,
    )
    op.add_column("homework_materials", sa.Column("storage_key", sa.String(length=512), nullable=True))
    op.add_column("homework_materials", sa.Column("filename", sa.String(length=255), nullable=True))
    op.add_column("homework_materials", sa.Column("content_type", sa.String(length=127), nullable=True))
    op.add_column("homework_materials", sa.Column("size_bytes", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_homework_material_source", "homework_materials",
        "(url IS NOT NULL) OR (storage_key IS NOT NULL)",
    )

    # ── submission_attachments: multiple files/voice notes per submission ──
    op.create_table(
        "submission_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("submission_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False, server_default="file"),
        sa.Column("external_url", sa.String(length=512), nullable=True),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=127), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["submission_id"], ["homework_submissions.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "(storage_key IS NOT NULL) OR (external_url IS NOT NULL)",
            name="ck_submission_attachment_source",
        ),
    )
    op.create_index("ix_submission_attachment_submission", "submission_attachments", ["submission_id"])

    # ── homework_visibility_locks: one row per student ──
    op.create_table(
        "homework_visibility_locks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column("set_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["set_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("student_id", name="uq_visibility_lock_student"),
    )
    op.create_index(op.f("ix_homework_visibility_locks_student_id"), "homework_visibility_locks", ["student_id"])


def downgrade() -> None:
    op.drop_table("homework_visibility_locks")

    op.drop_table("submission_attachments")

    op.drop_constraint("ck_homework_material_source", "homework_materials", type_="check")
    op.drop_column("homework_materials", "size_bytes")
    op.drop_column("homework_materials", "content_type")
    op.drop_column("homework_materials", "filename")
    op.drop_column("homework_materials", "storage_key")
    op.alter_column(
        "homework_materials", "url",
        existing_type=sa.String(length=512), nullable=False,
    )

    op.drop_constraint("uq_homework_lesson_category", "homework", type_="unique")
    op.create_unique_constraint("homework_lesson_id_key", "homework", ["lesson_id"])
    op.drop_column("homework", "category")
