"""Pydantic schemas for the academic calendar domain."""

from datetime import date
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.academic import PeriodType


# ── Periods ─────────────────────────────────────────────────────────

class PeriodCreate(BaseModel):
    kind: PeriodType
    title: Optional[str] = None
    starts_on: date
    ends_on: date
    quarter_index: Optional[int] = Field(default=None, ge=1, le=4)
    topics: Optional[str] = None


class PeriodUpdate(BaseModel):
    title: Optional[str] = None
    starts_on: Optional[date] = None
    ends_on: Optional[date] = None
    quarter_index: Optional[int] = Field(default=None, ge=1, le=4)
    topics: Optional[str] = None


class PeriodRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    year_id: int
    kind: PeriodType
    title: Optional[str] = None
    starts_on: date
    ends_on: date
    quarter_index: Optional[int] = None
    is_auto: bool
    topics: Optional[str] = None


# ── Years ───────────────────────────────────────────────────────────

class YearCreate(BaseModel):
    label: str = Field(min_length=4, max_length=16)   # "2025/2026"
    starts_on: date
    ends_on: date
    is_current: bool = False


class YearUpdate(BaseModel):
    label: Optional[str] = Field(default=None, min_length=4, max_length=16)
    starts_on: Optional[date] = None
    ends_on: Optional[date] = None
    is_current: Optional[bool] = None


class YearRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    label: str
    starts_on: date
    ends_on: date
    is_current: bool
    periods: List[PeriodRead] = []


# ── Non-working days for the schedule (lightweight format) ────────────────────

class NonWorkingDay(BaseModel):
    """A break day or holiday - for display in the schedule."""
    date: date
    kind: PeriodType            # vacation | holiday
    title: Optional[str] = None