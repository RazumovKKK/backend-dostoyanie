"""Schedule domain ORM models."""

from datetime import datetime, date, time
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Time,
    Text,
    UniqueConstraint,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.gradebook import WorkCategory, _wc_values


class Subject(Base):
    """Normalized subject catalog. One row per real subject."""

    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False, index=True
    )  # e.g. "mathematics"
    short_code: Mapped[Optional[str]] = mapped_column(
        String(16), unique=True, nullable=True
    )  # "MATH"
    color: Mapped[Optional[str]] = mapped_column(String(9), nullable=True)  # "#RRGGBB"

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    templates: Mapped[List["ScheduleTemplate"]] = relationship(
        "ScheduleTemplate", back_populates="subject"
    )
    lessons: Mapped[List["Lesson"]] = relationship(
        "Lesson", back_populates="subject"
    )


class ClassGroup(Base):
    """A class/cohort students belong to and lessons are scheduled for."""

    __tablename__ = "class_groups"
    __table_args__ = (
        UniqueConstraint("name", "academic_year", name="uq_group_name_year"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # e.g. "9A"
    academic_year: Mapped[str] = mapped_column(
        String(9), nullable=False, index=True
    )  # "2025/2026"

    homeroom_teacher_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    homeroom_teacher: Mapped[Optional["User"]] = relationship(  # noqa: F821
        "User", foreign_keys=[homeroom_teacher_id]
    )
    templates: Mapped[List["ScheduleTemplate"]] = relationship(
        "ScheduleTemplate", back_populates="group"
    )
    lessons: Mapped[List["Lesson"]] = relationship(
        "Lesson", back_populates="group"
    )


class TimePeriod(Base):
    """
    A reusable time-row (e.g. "1 урок" 08:30–09:15).

    NOTE: With the move to free-time lessons, periods are no longer the source
    of truth for a lesson's clock time — they're optional metadata / a labelling
    convenience and still drive template generation. New ad-hoc and recurring
    lessons carry their own starts_at/ends_at.
    """

    __tablename__ = "time_periods"
    __table_args__ = (
        UniqueConstraint("order_index", name="uq_period_order"),
        CheckConstraint("ends_at > starts_at", name="ck_period_time_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    label: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    starts_at: Mapped[time] = mapped_column(Time, nullable=False)
    ends_at: Mapped[time] = mapped_column(Time, nullable=False)

    templates: Mapped[List["ScheduleTemplate"]] = relationship(
        "ScheduleTemplate", back_populates="period"
    )
    lessons: Mapped[List["Lesson"]] = relationship(
        "Lesson", back_populates="period"
    )


class ScheduleTemplate(Base):
    """
    Recurring weekly pattern: "group X has subject Y in period P on weekday D,
    taught by teacher T, valid from date A to date B".

    Templates remain period-based (a term-level structural grid). Lessons
    generated from them copy the period's clock time into starts_at/ends_at.
    """

    __tablename__ = "schedule_templates"
    __table_args__ = (
        UniqueConstraint(
            "group_id", "day_of_week", "period_id", "valid_from",
            name="uq_template_group_slot",
        ),
        CheckConstraint(
            "day_of_week BETWEEN 1 AND 7", name="ck_template_day_of_week"
        ),
        CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="ck_template_valid_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    group_id: Mapped[int] = mapped_column(
        ForeignKey("class_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    period_id: Mapped[int] = mapped_column(
        ForeignKey("time_periods.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    day_of_week: Mapped[int] = mapped_column(SmallInteger, nullable=False, index=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)

    room: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    created_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    group: Mapped["ClassGroup"] = relationship("ClassGroup", back_populates="templates")
    subject: Mapped["Subject"] = relationship("Subject", back_populates="templates")
    teacher: Mapped["User"] = relationship("User", foreign_keys=[teacher_id])  # noqa: F821
    period: Mapped["TimePeriod"] = relationship("TimePeriod", back_populates="templates")
    created_by: Mapped[Optional["User"]] = relationship(  # noqa: F821
        "User", foreign_keys=[created_by_id]
    )
    lessons: Mapped[List["Lesson"]] = relationship(
        "Lesson", back_populates="template"
    )


class LessonSeries(Base):
    """
    A recurring lesson plan and its generated dated occurrences (`Lesson` rows).

    Free-time based: the series carries starts_at/ends_at (clock times) repeated
    every `interval_weeks` on `day_of_week` from start_date to until_date.
    """

    __tablename__ = "lesson_series"
    __table_args__ = (
        CheckConstraint("day_of_week BETWEEN 1 AND 7", name="ck_series_day_of_week"),
        CheckConstraint(
            "interval_weeks BETWEEN 1 AND 8", name="ck_series_interval_weeks"
        ),
        CheckConstraint("until_date >= start_date", name="ck_series_date_range"),
        CheckConstraint("ends_at > starts_at", name="ck_series_time_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    group_id: Mapped[int] = mapped_column(
        ForeignKey("class_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    day_of_week: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    interval_weeks: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    until_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    # Free-time clock window stamped onto each occurrence.
    starts_at: Mapped[time] = mapped_column(Time, nullable=False)
    ends_at: Mapped[time] = mapped_column(Time, nullable=False)

    room: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    topic: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    created_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    group: Mapped["ClassGroup"] = relationship("ClassGroup")
    subject: Mapped["Subject"] = relationship("Subject")
    teacher: Mapped["User"] = relationship("User", foreign_keys=[teacher_id])  # noqa: F821
    created_by: Mapped[Optional["User"]] = relationship(  # noqa: F821
        "User", foreign_keys=[created_by_id]
    )
    lessons: Mapped[List["Lesson"]] = relationship(
        "Lesson", back_populates="series"
    )


class Lesson(Base):
    """
    A concrete dated lesson for a group, occupying a free clock window
    [starts_at, ends_at) on lesson_date.

    May be generated from a ScheduleTemplate, belong to a LessonSeries, or be
    a one-off. `period_id` is optional metadata (kept for template-derived
    lessons and labelling); it no longer defines the lesson's time.

    Conflict rule (enforced in the service layer, not by a DB constraint,
    because time-overlap can't be a UNIQUE constraint): a lesson conflicts if
    it overlaps in time on the same date with another lesson sharing the same
    group OR the same teacher.
    """

    __tablename__ = "lessons"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ck_lesson_time_order"),
        # Query helpers for the overlap check and range reads.
        Index("ix_lesson_group_date", "group_id", "lesson_date"),
        Index("ix_lesson_teacher_date", "teacher_id", "lesson_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    template_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("schedule_templates.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    series_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("lesson_series.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    group_id: Mapped[int] = mapped_column(
        ForeignKey("class_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # period_id is now OPTIONAL — free-time lessons may have none.
    period_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("time_periods.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    lesson_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    # Free clock window — the new source of truth for time.
    starts_at: Mapped[time] = mapped_column(Time, nullable=False)
    ends_at: Mapped[time] = mapped_column(Time, nullable=False)

    room: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    topic: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    is_cancelled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # placeholder lesson for an assignment tied to a subject, not a schedule slot
    is_assignment: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="false")

    created_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    template: Mapped[Optional["ScheduleTemplate"]] = relationship(
        "ScheduleTemplate", back_populates="lessons"
    )
    series: Mapped[Optional["LessonSeries"]] = relationship(
        "LessonSeries", back_populates="lessons"
    )
    group: Mapped["ClassGroup"] = relationship("ClassGroup", back_populates="lessons")
    subject: Mapped["Subject"] = relationship("Subject", back_populates="lessons")
    teacher: Mapped["User"] = relationship("User", foreign_keys=[teacher_id])  # noqa: F821
    period: Mapped[Optional["TimePeriod"]] = relationship(
        "TimePeriod", back_populates="lessons"
    )
    created_by: Mapped[Optional["User"]] = relationship(  # noqa: F821
        "User", foreign_keys=[created_by_id]
    )
    # A lesson may carry both a HOMEWORK and a CLASSWORK assignment (see
    # Homework.category). `homework`/`classwork` below are convenience
    # accessors over this list — kept so existing `lesson.homework` call
    # sites (service layer + Pydantic `from_attributes` reads) don't need
    # to change. Requires `assignments` to be eager-loaded (selectinload);
    # touching either property on a lazy-loaded instance outside an async
    # session will raise MissingGreenlet.
    assignments: Mapped[List["Homework"]] = relationship(
        "Homework",
        back_populates="lesson",
        cascade="all, delete-orphan",
    )

    @property
    def homework(self) -> Optional["Homework"]:
        return next((h for h in self.assignments if h.category == WorkCategory.HOMEWORK), None)

    @property
    def classwork(self) -> Optional["Homework"]:
        return next((h for h in self.assignments if h.category == WorkCategory.CLASSWORK), None)


class Homework(Base):
    """
    An assignment attached to a specific lesson — either HOMEWORK or
    CLASSWORK (see `category`). A lesson may have at most one of each
    (uq_homework_lesson_category), so the "one homework per lesson" rule
    from before this field existed still holds per category.
    """

    __tablename__ = "homework"
    __table_args__ = (
        UniqueConstraint("lesson_id", "category", name="uq_homework_lesson_category"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    lesson_id: Mapped[int] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[WorkCategory] = mapped_column(
        SAEnum(WorkCategory, name="workcategory", native_enum=False, length=32, values_callable=_wc_values),
        nullable=False,
        default=WorkCategory.HOMEWORK,
    )

    description: Mapped[str] = mapped_column(Text, nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    attachment_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    lesson: Mapped["Lesson"] = relationship("Lesson", back_populates="assignments")