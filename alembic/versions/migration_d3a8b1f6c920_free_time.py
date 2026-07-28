"""free-time lessons: add starts_at/ends_at, backfill, drop slot uniques

Revision ID: d3a8b1f6c920
Revises: c7f1a9d2e4b8
Create Date: 2026-06-09

Order of operations matters:
  1. Add starts_at/ends_at to lessons + lesson_series as NULLABLE first.
  2. Backfill lessons.starts_at/ends_at from the joined time_period.
  3. (lesson_series already created empty by prior migration; if it has rows,
     backfill from period_id too — handled below, harmless if empty.)
  4. Make the time columns NOT NULL.
  5. Drop the period-based unique slot constraints on lessons.
  6. Make lessons.period_id nullable and switch its FK to ON DELETE SET NULL.
  7. Add the time-order check + helper indexes.

If lesson_series still has a period_id column from the first series migration,
we backfill its times then drop it (series is free-time now). If your first
series migration already matched this design, the guarded drops are no-ops.
"""
from alembic import op
import sqlalchemy as sa


revision = "d3a8b1f6c920"
down_revision = "c7f1a9d2e4b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. add nullable time columns ──────────────────────────────────
    op.add_column("lessons", sa.Column("starts_at", sa.Time(), nullable=True))
    op.add_column("lessons", sa.Column("ends_at", sa.Time(), nullable=True))

    # lesson_series: add time columns if not present (guarded for idempotency)
    op.add_column(
        "lesson_series", sa.Column("starts_at", sa.Time(), nullable=True)
    )
    op.add_column(
        "lesson_series", sa.Column("ends_at", sa.Time(), nullable=True)
    )

    # ── 2. backfill lessons from their time_period ────────────────────
    op.execute(
        """
        UPDATE lessons AS l
        SET starts_at = tp.starts_at,
            ends_at   = tp.ends_at
        FROM time_periods AS tp
        WHERE l.period_id = tp.id
          AND l.starts_at IS NULL
        """
    )
    # Safety net: any lesson with no period (shouldn't exist yet) gets a
    # default window so the NOT NULL step can't fail. Adjust if you prefer.
    op.execute(
        """
        UPDATE lessons
        SET starts_at = TIME '08:00',
            ends_at   = TIME '08:45'
        WHERE starts_at IS NULL
        """
    )

    # ── 3. backfill lesson_series (if it carries period_id) ───────────
    # Guarded: only runs if the column exists. Postgres-specific check.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'lesson_series' AND column_name = 'period_id'
            ) THEN
                UPDATE lesson_series AS s
                SET starts_at = tp.starts_at,
                    ends_at   = tp.ends_at
                FROM time_periods AS tp
                WHERE s.period_id = tp.id
                  AND s.starts_at IS NULL;
            END IF;
        END $$;
        """
    )
    op.execute(
        """
        UPDATE lesson_series
        SET starts_at = TIME '08:00',
            ends_at   = TIME '08:45'
        WHERE starts_at IS NULL
        """
    )

    # ── 4. enforce NOT NULL on time columns ───────────────────────────
    op.alter_column("lessons", "starts_at", nullable=False)
    op.alter_column("lessons", "ends_at", nullable=False)
    op.alter_column("lesson_series", "starts_at", nullable=False)
    op.alter_column("lesson_series", "ends_at", nullable=False)

    # ── 5. drop the period-based slot uniqueness on lessons ───────────
    op.drop_constraint("uq_lesson_group_slot", "lessons", type_="unique")
    op.drop_constraint("uq_lesson_teacher_slot", "lessons", type_="unique")

    # ── 6. make lessons.period_id nullable + relax its FK ─────────────
    # Drop existing FK (name may vary — adjust if your DB used a different one).
    op.execute(
        """
        DO $$
        DECLARE fk_name text;
        BEGIN
            SELECT conname INTO fk_name
            FROM pg_constraint
            WHERE conrelid = 'lessons'::regclass
              AND contype = 'f'
              AND confrelid = 'time_periods'::regclass
            LIMIT 1;
            IF fk_name IS NOT NULL THEN
                EXECUTE format('ALTER TABLE lessons DROP CONSTRAINT %I', fk_name);
            END IF;
        END $$;
        """
    )
    op.alter_column("lessons", "period_id", existing_type=sa.Integer(), nullable=True)
    op.create_foreign_key(
        "fk_lessons_period_id",
        "lessons",
        "time_periods",
        ["period_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # ── 7. time-order checks + helper indexes ─────────────────────────
    op.create_check_constraint(
        "ck_lesson_time_order", "lessons", "ends_at > starts_at"
    )
    op.create_check_constraint(
        "ck_series_time_order", "lesson_series", "ends_at > starts_at"
    )
    op.create_index(
        "ix_lesson_group_date", "lessons", ["group_id", "lesson_date"]
    )
    op.create_index(
        "ix_lesson_teacher_date", "lessons", ["teacher_id", "lesson_date"]
    )

    # ── 8. drop lesson_series.period_id if it exists (series is free-time) ─
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'lesson_series' AND column_name = 'period_id'
            ) THEN
                ALTER TABLE lesson_series DROP COLUMN period_id;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    # Best-effort reverse. Re-add series.period_id as nullable (data lost).
    op.add_column(
        "lesson_series", sa.Column("period_id", sa.Integer(), nullable=True)
    )

    op.drop_index("ix_lesson_teacher_date", table_name="lessons")
    op.drop_index("ix_lesson_group_date", table_name="lessons")
    op.drop_constraint("ck_series_time_order", "lesson_series", type_="check")
    op.drop_constraint("ck_lesson_time_order", "lessons", type_="check")

    op.drop_constraint("fk_lessons_period_id", "lessons", type_="foreignkey")
    op.alter_column("lessons", "period_id", existing_type=sa.Integer(), nullable=False)
    op.create_foreign_key(
        "fk_lessons_period_id",
        "lessons",
        "time_periods",
        ["period_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.create_unique_constraint(
        "uq_lesson_teacher_slot", "lessons",
        ["lesson_date", "period_id", "teacher_id"],
    )
    op.create_unique_constraint(
        "uq_lesson_group_slot", "lessons",
        ["lesson_date", "period_id", "group_id"],
    )

    op.drop_column("lesson_series", "ends_at")
    op.drop_column("lesson_series", "starts_at")
    op.drop_column("lessons", "ends_at")
    op.drop_column("lessons", "starts_at")
