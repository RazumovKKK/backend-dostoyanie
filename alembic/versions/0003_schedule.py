"""Add schedule domain + normalize Profile.grade/subject to FKs.

Revision ID: 0003_schedule
Revises: 0002_novice
Create Date: 2026-06-01

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0003_schedule"
down_revision: Union[str, None] = "0002_novice"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── subjects ────────────────────────────────────────────────────
    op.create_table(
        "subjects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("short_code", sa.String(length=16), nullable=True),
        sa.Column("color", sa.String(length=9), nullable=True),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("name", name="uq_subjects_name"),
        sa.UniqueConstraint("short_code", name="uq_subjects_short_code"),
    )
    op.create_index("ix_subjects_name", "subjects", ["name"])

    # ── class_groups ────────────────────────────────────────────────
    op.create_table(
        "class_groups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=16), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=False),
        sa.Column(
            "homeroom_teacher_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("name", "academic_year", name="uq_group_name_year"),
    )
    op.create_index("ix_class_groups_name", "class_groups", ["name"])
    op.create_index(
        "ix_class_groups_academic_year", "class_groups", ["academic_year"]
    )

    # ── time_periods ────────────────────────────────────────────────
    op.create_table(
        "time_periods",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=64), nullable=True),
        sa.Column("starts_at", sa.Time(), nullable=False),
        sa.Column("ends_at", sa.Time(), nullable=False),
        sa.UniqueConstraint("order_index", name="uq_period_order"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_period_time_order"),
    )
    op.create_index("ix_time_periods_order_index", "time_periods", ["order_index"])

    # ── schedule_templates ──────────────────────────────────────────
    op.create_table(
        "schedule_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "group_id",
            sa.Integer(),
            sa.ForeignKey("class_groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "subject_id",
            sa.Integer(),
            sa.ForeignKey("subjects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "teacher_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "period_id",
            sa.Integer(),
            sa.ForeignKey("time_periods.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("room", sa.String(length=32), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "group_id", "day_of_week", "period_id", "valid_from",
            name="uq_template_group_slot",
        ),
        sa.CheckConstraint(
            "day_of_week BETWEEN 1 AND 7", name="ck_template_day_of_week"
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="ck_template_valid_range",
        ),
    )
    op.create_index("ix_schedule_templates_group_id", "schedule_templates", ["group_id"])
    op.create_index("ix_schedule_templates_teacher_id", "schedule_templates", ["teacher_id"])
    op.create_index("ix_schedule_templates_day_of_week", "schedule_templates", ["day_of_week"])
    op.create_index("ix_schedule_templates_valid_from", "schedule_templates", ["valid_from"])
    op.create_index("ix_schedule_templates_valid_to", "schedule_templates", ["valid_to"])

    # ── lessons ─────────────────────────────────────────────────────
    op.create_table(
        "lessons",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "template_id",
            sa.Integer(),
            sa.ForeignKey("schedule_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "group_id",
            sa.Integer(),
            sa.ForeignKey("class_groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "subject_id",
            sa.Integer(),
            sa.ForeignKey("subjects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "teacher_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "period_id",
            sa.Integer(),
            sa.ForeignKey("time_periods.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("lesson_date", sa.Date(), nullable=False),
        sa.Column("room", sa.String(length=32), nullable=True),
        sa.Column("topic", sa.String(length=255), nullable=True),
        sa.Column(
            "is_cancelled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("cancellation_reason", sa.String(length=255), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "lesson_date", "period_id", "group_id", name="uq_lesson_group_slot"
        ),
        sa.UniqueConstraint(
            "lesson_date", "period_id", "teacher_id", name="uq_lesson_teacher_slot"
        ),
    )
    op.create_index("ix_lessons_template_id", "lessons", ["template_id"])
    op.create_index("ix_lessons_group_id", "lessons", ["group_id"])
    op.create_index("ix_lessons_subject_id", "lessons", ["subject_id"])
    op.create_index("ix_lessons_teacher_id", "lessons", ["teacher_id"])
    op.create_index("ix_lessons_period_id", "lessons", ["period_id"])
    op.create_index("ix_lessons_lesson_date", "lessons", ["lesson_date"])
    # Composite index for the most common query (week view for one group).
    op.create_index(
        "ix_lessons_group_date", "lessons", ["group_id", "lesson_date"]
    )
    op.create_index(
        "ix_lessons_teacher_date", "lessons", ["teacher_id", "lesson_date"]
    )

    # ── homework ────────────────────────────────────────────────────
    op.create_table(
        "homework",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "lesson_id",
            sa.Integer(),
            sa.ForeignKey("lessons.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("attachment_url", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_homework_lesson_id", "homework", ["lesson_id"])

    # ── profiles: normalize grade/subject to FKs ────────────────────
    # Add the new FK columns (nullable so existing rows stay valid).
    op.add_column(
        "profiles",
        sa.Column("class_group_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "profiles",
        sa.Column("subject_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_profiles_class_group_id",
        "profiles", "class_groups",
        ["class_group_id"], ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_profiles_subject_id",
        "profiles", "subjects",
        ["subject_id"], ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_profiles_class_group_id", "profiles", ["class_group_id"])
    op.create_index("ix_profiles_subject_id", "profiles", ["subject_id"])

    # ─────────────────────────────────────────────────────────────────
    # OPTIONAL DATA BACKFILL — uncomment if you have existing profiles
    # with grade/subject strings you want to preserve.
    #
    # This creates class_groups / subjects from distinct string values
    # and points the new FK columns at them. Adjust academic_year as
    # appropriate for your current term.
    # ─────────────────────────────────────────────────────────────────
    #
    # conn = op.get_bind()
    # conn.execute(sa.text("""
    #     INSERT INTO subjects (name, is_active, created_at)
    #     SELECT DISTINCT subject, TRUE, NOW()
    #     FROM profiles
    #     WHERE subject IS NOT NULL AND subject <> ''
    #     ON CONFLICT (name) DO NOTHING;
    # """))
    # conn.execute(sa.text("""
    #     INSERT INTO class_groups (name, academic_year, is_active, created_at)
    #     SELECT DISTINCT grade, '2025/2026', TRUE, NOW()
    #     FROM profiles
    #     WHERE grade IS NOT NULL AND grade <> ''
    #     ON CONFLICT (name, academic_year) DO NOTHING;
    # """))
    # conn.execute(sa.text("""
    #     UPDATE profiles p
    #     SET class_group_id = cg.id
    #     FROM class_groups cg
    #     WHERE cg.name = p.grade AND cg.academic_year = '2025/2026';
    # """))
    # conn.execute(sa.text("""
    #     UPDATE profiles p
    #     SET subject_id = s.id
    #     FROM subjects s
    #     WHERE s.name = p.subject;
    # """))

    # Drop the old string columns.
    op.drop_column("profiles", "grade")
    op.drop_column("profiles", "subject")


def downgrade() -> None:
    # Restore the old string columns on profiles.
    op.add_column(
        "profiles",
        sa.Column("subject", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "profiles",
        sa.Column("grade", sa.String(length=16), nullable=True),
    )

    op.drop_index("ix_profiles_subject_id", table_name="profiles")
    op.drop_index("ix_profiles_class_group_id", table_name="profiles")
    op.drop_constraint("fk_profiles_subject_id", "profiles", type_="foreignkey")
    op.drop_constraint("fk_profiles_class_group_id", "profiles", type_="foreignkey")
    op.drop_column("profiles", "subject_id")
    op.drop_column("profiles", "class_group_id")

    op.drop_table("homework")
    op.drop_table("lessons")
    op.drop_table("schedule_templates")
    op.drop_table("time_periods")
    op.drop_table("class_groups")
    op.drop_table("subjects")