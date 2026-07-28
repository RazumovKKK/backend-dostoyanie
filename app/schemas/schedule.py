"""Pydantic schemas for the schedule domain (free-time lessons)."""

from datetime import date, datetime, time
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.gradebook import WorkCategory
from app.schemas.academic import NonWorkingDay


# ──────────────────────────────────────────────────────────────────────
#  Subjects
# ──────────────────────────────────────────────────────────────────────

class SubjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    short_code: Optional[str] = Field(default=None, max_length=16)
    color: Optional[str] = Field(default=None, max_length=9)


class SubjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    short_code: Optional[str] = Field(default=None, max_length=16)
    color: Optional[str] = Field(default=None, max_length=9)
    is_active: Optional[bool] = None


class SubjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    short_code: Optional[str] = None
    color: Optional[str] = None
    is_active: bool
    created_at: datetime


# ──────────────────────────────────────────────────────────────────────
#  Class groups
# ──────────────────────────────────────────────────────────────────────

class ClassGroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=16)
    academic_year: str = Field(min_length=4, max_length=9)  # e.g. "2025/2026"
    homeroom_teacher_id: Optional[int] = None


class ClassGroupUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=16)
    academic_year: Optional[str] = Field(default=None, min_length=4, max_length=9)
    homeroom_teacher_id: Optional[int] = None
    is_active: Optional[bool] = None


class ClassGroupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    academic_year: str
    homeroom_teacher_id: Optional[int] = None
    is_active: bool
    created_at: datetime


# ──────────────────────────────────────────────────────────────────────
#  Time periods (still used for templates + optional labelling)
# ──────────────────────────────────────────────────────────────────────

class TimePeriodCreate(BaseModel):
    order_index: int = Field(ge=1, le=20)
    label: Optional[str] = Field(default=None, max_length=64)
    starts_at: time
    ends_at: time

    @field_validator("ends_at")
    @classmethod
    def _ends_after_starts(cls, v: time, info):
        starts = info.data.get("starts_at")
        if starts and v <= starts:
            raise ValueError("ends_at must be after starts_at")
        return v


class TimePeriodUpdate(BaseModel):
    order_index: Optional[int] = Field(default=None, ge=1, le=20)
    label: Optional[str] = Field(default=None, max_length=64)
    starts_at: Optional[time] = None
    ends_at: Optional[time] = None


class TimePeriodRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_index: int
    label: Optional[str] = None
    starts_at: time
    ends_at: time


# ──────────────────────────────────────────────────────────────────────
#  Schedule templates (recurring weekly pattern — still period-based)
# ──────────────────────────────────────────────────────────────────────

class ScheduleTemplateCreate(BaseModel):
    group_id: int
    subject_id: int
    teacher_id: int
    period_id: int
    day_of_week: int = Field(ge=1, le=7, description="1=Mon … 7=Sun (ISO)")
    valid_from: date
    valid_to: Optional[date] = None
    room: Optional[str] = Field(default=None, max_length=32)


class ScheduleTemplateUpdate(BaseModel):
    subject_id: Optional[int] = None
    teacher_id: Optional[int] = None
    period_id: Optional[int] = None
    day_of_week: Optional[int] = Field(default=None, ge=1, le=7)
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    room: Optional[str] = Field(default=None, max_length=32)


class ScheduleTemplateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    group_id: int
    subject_id: int
    teacher_id: int
    period_id: int
    day_of_week: int
    valid_from: date
    valid_to: Optional[date] = None
    room: Optional[str] = None
    created_by_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime


# ──────────────────────────────────────────────────────────────────────
#  Homework
# ──────────────────────────────────────────────────────────────────────

class HomeworkCreate(BaseModel):
    description: str = Field(min_length=1)
    due_date: Optional[date] = None
    attachment_url: Optional[str] = Field(default=None, max_length=512)


class HomeworkUpdate(BaseModel):
    description: Optional[str] = Field(default=None, min_length=1)
    due_date: Optional[date] = None
    attachment_url: Optional[str] = Field(default=None, max_length=512)


class HomeworkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    lesson_id: int
    category: WorkCategory
    description: str
    due_date: Optional[date] = None
    attachment_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# ──────────────────────────────────────────────────────────────────────
#  Lessons (free-time: starts_at/ends_at are the source of truth)
# ──────────────────────────────────────────────────────────────────────

class LessonCreate(BaseModel):
    """One-off lesson at a free clock window."""
    group_id: int
    subject_id: int
    teacher_id: int
    lesson_date: date
    starts_at: time
    ends_at: time
    period_id: Optional[int] = None  # optional label/anchor
    room: Optional[str] = Field(default=None, max_length=32)
    topic: Optional[str] = Field(default=None, max_length=255)
    is_assignment: bool = False       # assignment tied to a subject, not a schedule slot

    @model_validator(mode="after")
    def _check_window(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class LessonUpdate(BaseModel):
    """Edits to a single dated lesson."""
    subject_id: Optional[int] = None
    teacher_id: Optional[int] = None
    lesson_date: Optional[date] = None
    starts_at: Optional[time] = None
    ends_at: Optional[time] = None
    period_id: Optional[int] = None
    room: Optional[str] = Field(default=None, max_length=32)
    topic: Optional[str] = Field(default=None, max_length=255)
    is_cancelled: Optional[bool] = None
    cancellation_reason: Optional[str] = Field(default=None, max_length=255)


class LessonRead(BaseModel):
    """Lesson with nested refs — what the grid renders."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    template_id: Optional[int] = None
    series_id: Optional[int] = None
    group_id: int
    subject_id: int
    teacher_id: int
    period_id: Optional[int] = None
    lesson_date: date
    starts_at: time
    ends_at: time
    room: Optional[str] = None
    topic: Optional[str] = None
    is_cancelled: bool
    is_assignment: bool = False
    cancellation_reason: Optional[str] = None

    subject: Optional[SubjectRead] = None
    period: Optional[TimePeriodRead] = None
    homework: Optional[HomeworkRead] = None
    classwork: Optional[HomeworkRead] = None
    teacher_name: Optional[str] = None


# ──────────────────────────────────────────────────────────────────────
#  Week view payload
# ──────────────────────────────────────────────────────────────────────

class WeekScheduleResponse(BaseModel):
    """All lessons for a group/teacher in a date range, plus the period rows."""
    range_start: date
    range_end: date
    periods: List[TimePeriodRead]
    lessons: List[LessonRead]
    non_working_days: list[NonWorkingDay] = []


# ──────────────────────────────────────────────────────────────────────
#  Template-driven lesson generation
# ──────────────────────────────────────────────────────────────────────

class GenerateLessonsRequest(BaseModel):
    range_start: date
    range_end: date
    group_id: Optional[int] = None
    overwrite_existing: bool = False


class GenerateLessonsResult(BaseModel):
    created: int
    skipped: int
    range_start: date
    range_end: date


# ──────────────────────────────────────────────────────────────────────
#  Recurring lessons (free-form series, free-time)
# ──────────────────────────────────────────────────────────────────────

class RecurringLessonCreate(BaseModel):
    """
    Repeating lesson. First occurrence on `lesson_date` at [starts_at, ends_at);
    repeats every `interval_weeks` weeks on the same weekday up to `until_date`.

    overwrite_existing=False → on any time-overlap, create nothing and return
    409 with the busy dates. =True → delete overlapping lessons first.
    """
    group_id: int
    subject_id: int
    teacher_id: int
    lesson_date: date
    until_date: date
    starts_at: time
    ends_at: time
    interval_weeks: int = Field(default=1, ge=1, le=8)
    room: Optional[str] = Field(default=None, max_length=32)
    topic: Optional[str] = Field(default=None, max_length=255)
    overwrite_existing: bool = False

    @model_validator(mode="after")
    def _check(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        if self.until_date < self.lesson_date:
            raise ValueError("until_date must be on or after lesson_date")
        return self


class RecurringLessonResult(BaseModel):
    series_id: int
    created: int
    overwritten: int
    occurrence_dates: List[date]


class RecurringConflictResponse(BaseModel):
    detail: str = "recurring_conflict"
    busy_dates: List[date]
    total_occurrences: int


# ──────────────────────────────────────────────────────────────────────
#  Delete scope
# ──────────────────────────────────────────────────────────────────────

class LessonDeleteScope(str, Enum):
    THIS = "this"
    FUTURE = "future"
    ALL = "all"