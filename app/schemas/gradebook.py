"""Pydantic schemas for the gradebook domain."""

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.gradebook import WorkCategory, AttendanceStatus, SubmissionStatus, VisibilityLockLevel


# ── Grades ──────────────────────────────────────────────────────────

class GradeCreate(BaseModel):
    lesson_id: int
    student_id: int
    category: WorkCategory
    value: int = Field(ge=1, le=5)
    comment: Optional[str] = None
    attachment_url: Optional[str] = None


class GradeUpdate(BaseModel):
    category: Optional[WorkCategory] = None
    value: Optional[int] = Field(default=None, ge=1, le=5)
    comment: Optional[str] = None
    attachment_url: Optional[str] = None


class GradeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    lesson_id: int
    student_id: int
    category: WorkCategory
    value: int
    comment: Optional[str] = None
    attachment_url: Optional[str] = None
    submission_id: Optional[int] = None
    created_at: datetime
    subject_name: Optional[str] = None
    lesson_date: Optional[date] = None


# ── Attendance ──────────────────────────────────────────────────────

class AttendanceUpsert(BaseModel):
    lesson_id: int
    student_id: int
    status: AttendanceStatus
    late_minutes: Optional[int] = None
    comment: Optional[str] = None


class AttendanceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    lesson_id: int
    student_id: int
    status: AttendanceStatus
    late_minutes: Optional[int] = None
    comment: Optional[str] = None


# ── Homework materials ──────────────────────────────────────────────

class HomeworkMaterialCreate(BaseModel):
    # no hard length limit (the service trims to the column size) - otherwise
    # a long URL in the title caused a 422.
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    kind: str = Field(default="file")


class HomeworkMaterialRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    homework_id: int
    title: str
    kind: str
    url: Optional[str] = None
    filename: Optional[str] = None
    download_url: Optional[str] = None


# ── Homework submissions ────────────────────────────────────────────

class SubmissionCreate(BaseModel):
    """A student submits work. Attachments are added separately, see SubmissionAttachment*."""
    homework_id: int
    comment: Optional[str] = None


class SubmissionLinkCreate(BaseModel):
    external_url: str = Field(min_length=1, max_length=512)
    kind: str = Field(default="link", max_length=16)


class SubmissionAttachmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    filename: Optional[str] = None
    external_url: Optional[str] = None
    download_url: Optional[str] = None
    uploaded_by_id: Optional[int] = None


class SubmissionGrade(BaseModel):
    """A teacher reviews and (optionally) assigns a grade."""
    status: SubmissionStatus = SubmissionStatus.GRADED
    grade_value: Optional[int] = Field(default=None, ge=1, le=5)
    grade_comment: Optional[str] = None


class SubmissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    homework_id: int
    student_id: int
    status: SubmissionStatus
    comment: Optional[str] = None
    submitted_at: Optional[datetime] = None
    created_at: datetime
    attachments: List[SubmissionAttachmentRead] = []


# ── Visibility lock ───────────────────────────────────────────────────

class VisibilityLockUpdate(BaseModel):
    level: VisibilityLockLevel
    reason: Optional[str] = Field(default=None, max_length=255)


class VisibilityLockRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    student_id: int
    level: VisibilityLockLevel
    reason: Optional[str] = None
    set_by_id: Optional[int] = None


# ── Diary feed ───────────────────────────────────────────────────────

class DiaryMaterial(BaseModel):
    id: int
    title: str
    kind: str
    url: Optional[str] = None
    download_url: Optional[str] = None


class DiarySubmission(BaseModel):
    id: int
    status: SubmissionStatus
    comment: Optional[str] = None
    submitted_at: Optional[datetime] = None
    attachments: List[SubmissionAttachmentRead] = []


class AssignmentFeedItem(BaseModel):
    homework_id: int
    lesson_id: int
    category: WorkCategory
    subject_id: int
    description: str
    due_date: Optional[date] = None
    lesson_date: date
    materials: List[DiaryMaterial] = []
    submission: Optional[DiarySubmission] = None
    grade_value: Optional[int] = None
    grade_comment: Optional[str] = None


class TeacherStudentOverview(BaseModel):
    student_id: int
    full_name: Optional[str] = None
    total_assignments: int
    pending_review_count: int
    missing_count: int


# ── Summary (who submitted / who did not) ────────────────────────────────────

class HomeworkSummaryStudent(BaseModel):
    student_id: int
    full_name: Optional[str] = None
    status: SubmissionStatus
    grade_value: Optional[int] = None


class HomeworkSummary(BaseModel):
    homework_id: int
    total: int
    done: int
    not_done: int
    students: List[HomeworkSummaryStudent]

# ── Statistics ──────────────────────────────────────────────────────

class GradeDistribution(BaseModel):
    """Counts of grades by value."""
    five: int = 0
    four: int = 0
    three: int = 0
    two: int = 0
    total: int = 0


class AttendanceBreakdown(BaseModel):
    present: int = 0
    absent: int = 0       # unexcused
    late: int = 0
    excused: int = 0      # excused
    total: int = 0


class StudentStats(BaseModel):
    student_id: int
    full_name: Optional[str] = None
    average: Optional[float] = None       # average grade
    sou: Optional[float] = None           # learning-level % (SOU), from individual grades
    grades_count: int = 0
    absences: int = 0                     # unexcused absences
    excused: int = 0                      # excused absences
    lates: int = 0
    hw_on_time_pct: Optional[float] = None  # % of homework submitted on time


class ClassStats(BaseModel):
    """Summary class statistics for a quarter."""
    group_id: int
    quarter_index: Optional[int] = None
    range_start: date
    range_end: date
    students_count: int
    average: Optional[float] = None       # class average grade
    performance_pct: Optional[float] = None   # performance %
    quality_pct: Optional[float] = None       # quality of knowledge %
    sou_pct: Optional[float] = None           # learning level % (SOU)
    distribution: GradeDistribution
    attendance: AttendanceBreakdown
    students: List[StudentStats]