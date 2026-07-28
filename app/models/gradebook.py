"""Gradebook domain ORM models: grades, attendance, homework submissions."""

from datetime import datetime
from enum import Enum
from typing import List, Optional

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class WorkCategory(str, Enum):
    """Category of work a grade is given for."""
    CLASSWORK = "classwork"      # classwork
    HOMEWORK = "homework"        # homework
    CONTROL = "control"          # test
    SELFWORK = "selfwork"        # independent work
    EXAM = "exam"                # exam
    PROJECT = "project"          # project
    QUIZ = "quiz"                # quiz
    OTHER = "other"              # other


# for SAEnum: store/read .value (lowercase), not the member name (uppercase)
def _wc_values(enum_cls):
    return [e.value for e in enum_cls]


class AttendanceStatus(str, Enum):
    """Attendance status for a specific lesson."""
    PRESENT = "present"          # present
    ABSENT = "absent"            # absent
    LATE = "late"                # late
    EXCUSED = "excused"          # excused


class SubmissionStatus(str, Enum):
    """Status of a student's homework submission."""
    ASSIGNED = "assigned"        # assigned, not submitted yet
    SUBMITTED = "submitted"      # submitted, awaiting review
    GRADED = "graded"            # reviewed and graded
    RETURNED = "returned"        # returned for revision


class AttachmentKind(str, Enum):
    """Attachment type - drives the icon/player on the frontend."""
    PHOTO = "photo"
    VIDEO = "video"
    PRESENTATION = "presentation"
    AUDIO = "audio"               # voice message
    FILE = "file"
    LINK = "link"


class VisibilityLockLevel(str, Enum):
    """Access restriction for a student in the homework/classwork section."""
    NONE = "none"        # no restrictions
    PARTIAL = "partial"  # can see assignments but cannot submit
    FULL = "full"        # section fully hidden


class Grade(Base):
    """
    A grade for a student for work in a specific lesson.

    A student may have several grades for one lesson (different categories -
    e.g. both classwork and a quiz), so there is intentionally NO unique
    constraint on (lesson_id, student_id).
    """

    __tablename__ = "grades"
    __table_args__ = (
        Index("ix_grade_lesson_student", "lesson_id", "student_id"),
        Index("ix_grade_student", "student_id"),
        CheckConstraint("value BETWEEN 1 AND 5", name="ck_grade_value_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    lesson_id: Mapped[int] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    category: Mapped[WorkCategory] = mapped_column(
        SAEnum(WorkCategory, name="workcategory", native_enum=False, length=32, values_callable=_wc_values),
        nullable=False,
    )
    value: Mapped[int] = mapped_column(SmallInteger, nullable=False)  # 1..5
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    attachment_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    # If the grade was set automatically for a submission, this links to it.
    submission_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("homework_submissions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    created_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False,
    )

    lesson: Mapped["Lesson"] = relationship("Lesson", foreign_keys=[lesson_id])  # noqa: F821
    student: Mapped["User"] = relationship("User", foreign_keys=[student_id])  # noqa: F821


class Attendance(Base):
    """
    A student's attendance mark for a lesson. One status per (lesson, student).
    """

    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint("lesson_id", "student_id", name="uq_attendance_lesson_student"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    lesson_id: Mapped[int] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    status: Mapped[AttendanceStatus] = mapped_column(
        SAEnum(AttendanceStatus, name="attendancestatus", native_enum=False, length=16),
        nullable=False,
    )
    # Minutes late (for the LATE status), optional.
    late_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    comment: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    created_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False,
    )

    lesson: Mapped["Lesson"] = relationship("Lesson", foreign_keys=[lesson_id])  # noqa: F821
    student: Mapped["User"] = relationship("User", foreign_keys=[student_id])  # noqa: F821


class HomeworkMaterial(Base):
    """
    A learning material attached to homework (video, file, link).
    One homework may have several materials.

    The source is either an external link (url) or a file uploaded to object
    storage (storage_key). Exactly one of them is required
    (ck_homework_material_source).
    """

    __tablename__ = "homework_materials"
    __table_args__ = (
        CheckConstraint(
            "(url IS NOT NULL) OR (storage_key IS NOT NULL)",
            name="ck_homework_material_source",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    homework_id: Mapped[int] = mapped_column(
        ForeignKey("homework.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    # "photo" | "video" | "presentation" | "audio" | "file" | "link" - icon on the frontend.
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="file")

    url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)  # kind="link"

    # Uploaded file - a key in object storage (MinIO), not a public URL.
    # Served only through the access-checking proxy endpoint (see download_url).
    storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    content_type: Mapped[Optional[str]] = mapped_column(String(127), nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    homework: Mapped["Homework"] = relationship("Homework")  # noqa: F821

    @property
    def download_url(self) -> Optional[str]:
        """Proxy endpoint for uploaded files; None for links (use url instead)."""
        if self.storage_key:
            return f"/api/v1/gradebook/files/materials/{self.id}"
        return None


class HomeworkSubmission(Base):
    """
    A student's homework submission.

    When a student submits work, a row with status SUBMITTED is created and
    appears in the teacher's dashboard. The teacher reviews it and sets the
    status GRADED (a Grade can be created automatically - see the service).
    """

    __tablename__ = "homework_submissions"
    __table_args__ = (
        UniqueConstraint("homework_id", "student_id", name="uq_submission_hw_student"),
        Index("ix_submission_student", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    homework_id: Mapped[int] = mapped_column(
        ForeignKey("homework.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    status: Mapped[SubmissionStatus] = mapped_column(
        SAEnum(SubmissionStatus, name="submissionstatus", native_enum=False, length=16),
        nullable=False,
        default=SubmissionStatus.SUBMITTED,
    )
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    attachment_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False,
    )

    homework: Mapped["Homework"] = relationship("Homework")  # noqa: F821
    student: Mapped["User"] = relationship("User", foreign_keys=[student_id])  # noqa: F821
    attachments: Mapped[List["SubmissionAttachment"]] = relationship(
        "SubmissionAttachment", back_populates="submission", cascade="all, delete-orphan",
    )


class SubmissionAttachment(Base):
    """
    A file (or link) attached by a student to a homework/classwork submission.
    One submission may have several attachments, including a voice message
    (kind="audio"). The source is either an external link (external_url) or an
    uploaded file (storage_key); exactly one is required.
    """

    __tablename__ = "submission_attachments"
    __table_args__ = (
        CheckConstraint(
            "(storage_key IS NOT NULL) OR (external_url IS NOT NULL)",
            name="ck_submission_attachment_source",
        ),
        Index("ix_submission_attachment_submission", "submission_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("homework_submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="file")

    external_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    content_type: Mapped[Optional[str]] = mapped_column(String(127), nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Who attached it: usually the student (their submission); if a teacher
    # left a voice/file comment during review, this is the teacher's id.
    # Distinguishes "my files" from "teacher comment" on the frontend.
    uploaded_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    submission: Mapped["HomeworkSubmission"] = relationship(
        "HomeworkSubmission", back_populates="attachments"
    )

    @property
    def download_url(self) -> Optional[str]:
        if self.storage_key:
            return f"/api/v1/gradebook/files/submission-attachments/{self.id}"
        return None


class HomeworkVisibilityLock(Base):
    """
    A student's access restriction for the "Homework/classwork" section.
    One row per student (upsert, like Attendance). The restriction applies only
    to the student - it does not affect parents, teachers or admins.
    """

    __tablename__ = "homework_visibility_locks"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    level: Mapped[VisibilityLockLevel] = mapped_column(
        SAEnum(VisibilityLockLevel, name="visibilitylocklevel", native_enum=False, length=16),
        nullable=False,
        default=VisibilityLockLevel.NONE,
    )
    reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    set_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False,
    )

    student: Mapped["User"] = relationship("User", foreign_keys=[student_id])  # noqa: F821