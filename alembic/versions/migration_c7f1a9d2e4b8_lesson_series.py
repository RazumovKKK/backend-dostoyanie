"""add lesson_series table and lessons.series_id

Revision ID: c7f1a9d2e4b8
Revises: 0003_schedule
Create Date: 2026-06-09

NOTE: set down_revision to your current head (run `alembic heads` / check your
latest migration). Your memory mentioned `b2e4d03f8a95` as a recent revision —
if that's still head, use it; otherwise point this at whatever is current.
"""
from alembic import op
import sqlalchemy as sa


revision = "c7f1a9d2e4b8"
down_revision = "0003_schedule"  # <-- VERIFY this is your current head
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lesson_series",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("teacher_id", sa.Integer(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),
        sa.Column("interval_weeks", sa.SmallInteger(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("until_date", sa.Date(), nullable=False),
        sa.Column("room", sa.String(length=32), nullable=True),
        sa.Column("topic", sa.String(length=255), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "interval_weeks BETWEEN 1 AND 8", name="ck_series_interval_weeks"
        ),
        sa.CheckConstraint("day_of_week BETWEEN 1 AND 7", name="ck_series_day_of_week"),
        sa.CheckConstraint("until_date >= start_date", name="ck_series_date_range"),
        sa.ForeignKeyConstraint(
            ["group_id"], ["class_groups.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["teacher_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["period_id"], ["time_periods.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_lesson_series_id"), "lesson_series", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_lesson_series_group_id"), "lesson_series", ["group_id"], unique=False
    )
    op.create_index(
        op.f("ix_lesson_series_start_date"),
        "lesson_series",
        ["start_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_lesson_series_until_date"),
        "lesson_series",
        ["until_date"],
        unique=False,
    )

    op.add_column(
        "lessons", sa.Column("series_id", sa.Integer(), nullable=True)
    )
    op.create_index(
        op.f("ix_lessons_series_id"), "lessons", ["series_id"], unique=False
    )
    op.create_foreign_key(
        "fk_lessons_series_id",
        "lessons",
        "lesson_series",
        ["series_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_lessons_series_id", "lessons", type_="foreignkey")
    op.drop_index(op.f("ix_lessons_series_id"), table_name="lessons")
    op.drop_column("lessons", "series_id")

    op.drop_index(op.f("ix_lesson_series_until_date"), table_name="lesson_series")
    op.drop_index(op.f("ix_lesson_series_start_date"), table_name="lesson_series")
    op.drop_index(op.f("ix_lesson_series_group_id"), table_name="lesson_series")
    op.drop_index(op.f("ix_lesson_series_id"), table_name="lesson_series")
    op.drop_table("lesson_series")
