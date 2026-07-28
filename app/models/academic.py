"""Academic calendar: academic year, quarters, breaks, holidays, topics."""

from datetime import datetime, date
from enum import Enum
from typing import List, Optional

from sqlalchemy import (
    Date, DateTime, Enum as SAEnum, ForeignKey, SmallInteger, String,
    Text, UniqueConstraint, CheckConstraint, Boolean, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class PeriodType(str, Enum):
    """Type of period in the academic calendar."""
    QUARTER = "quarter"      # quarter (academic period)
    VACATION = "vacation"    # school break
    HOLIDAY = "holiday"      # holiday / non-working day


class AcademicYear(Base):
    """
    An academic year, e.g. "2025/2026", with overall start and end dates.
    Contains quarters, vacations (breaks) and holidays.
    """

    __tablename__ = "academic_years"
    __table_args__ = (
        UniqueConstraint("label", name="uq_academic_year_label"),
        CheckConstraint("ends_on > starts_on", name="ck_ay_date_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    label: Mapped[str] = mapped_column(String(16), nullable=False)  # "2025/2026"
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)   # 2025-09-01
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)     # 2026-05-31
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    periods: Mapped[List["AcademicPeriod"]] = relationship(
        "AcademicPeriod", back_populates="year",
        cascade="all, delete-orphan", order_by="AcademicPeriod.starts_on",
    )


class AcademicPeriod(Base):
    """
    A period within the academic year: quarter, break or holiday.

    * QUARTER  - a study period, usually 4 per year, with quarter_index (1..4).
    * VACATION - a break (autumn/winter/spring/summer); title is its name.
    * HOLIDAY  - a public / non-working day. May be auto-generated
                 (is_auto=True) from a fixed date, or added manually by an
                 admin (a moved day off -> is_auto=False).

    For single-day holidays, starts_on == ends_on.
    """

    __tablename__ = "academic_periods"
    __table_args__ = (
        CheckConstraint("ends_on >= starts_on", name="ck_ap_date_range"),
        CheckConstraint(
            "quarter_index IS NULL OR quarter_index BETWEEN 1 AND 4",
            name="ck_ap_quarter_index",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[PeriodType] = mapped_column(
        SAEnum(PeriodType, name="periodtype", native_enum=False, length=16),
        nullable=False,
    )
    title: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)  # e.g. "I quarter", "Autumn break", "March 8"
    starts_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    # only for QUARTER
    quarter_index: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)

    # only for HOLIDAY - whether it was auto-created
    is_auto: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # topics for the quarter - a plain list stored as text (one topic per line)
    topics: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    year: Mapped["AcademicYear"] = relationship("AcademicYear", back_populates="periods")