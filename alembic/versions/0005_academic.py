"""academic calendar: years, periods (quarters/vacations/holidays)

Revision ID: 0005_academic
Revises: 0004_gradebook
Create Date: 2026-07-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_academic"
down_revision = "0004_gradebook"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_years",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("label", sa.String(length=16), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("label", name="uq_academic_year_label"),
        sa.CheckConstraint("ends_on > starts_on", name="ck_ay_date_range"),
    )

    op.create_table(
        "academic_periods",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("year_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=128), nullable=True),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("quarter_index", sa.SmallInteger(), nullable=True),
        sa.Column("is_auto", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("topics", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.CheckConstraint("ends_on >= starts_on", name="ck_ap_date_range"),
        sa.CheckConstraint("quarter_index IS NULL OR quarter_index BETWEEN 1 AND 4", name="ck_ap_quarter_index"),
    )
    op.create_index(op.f("ix_academic_periods_year_id"), "academic_periods", ["year_id"])
    op.create_index(op.f("ix_academic_periods_starts_on"), "academic_periods", ["starts_on"])
    op.create_index(op.f("ix_academic_periods_ends_on"), "academic_periods", ["ends_on"])


def downgrade() -> None:
    op.drop_table("academic_periods")
    op.drop_table("academic_years")