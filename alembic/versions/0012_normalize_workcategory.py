"""normalize work category values to lowercase (mixed HOMEWORK/homework in db)

Revision ID: 0012_normalize_workcategory
Revises: 0011_lesson_is_assignment
Create Date: 2026-07-17
"""
from alembic import op

revision = "0012_normalize_workcategory"
down_revision = "0011_lesson_is_assignment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # the category columns are VARCHAR; lowercase all values so they match
    # the .value of the WorkCategory enum (classwork/homework/...).
    op.execute("UPDATE grades SET category = lower(category)")
    op.execute("UPDATE homework SET category = lower(category)")


def downgrade() -> None:
    # the reverse conversion is ambiguous - leave the values as they are
    pass
