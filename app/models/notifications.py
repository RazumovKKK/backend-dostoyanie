"""Notifications: in-app bell feed + email delivery log."""

from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import (
    Boolean, DateTime, Enum as SAEnum, ForeignKey, String, Text, Index, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base

class NotificationType(str, Enum):
    """Notification event type."""
    LESSONS_TOMORROW = "lessons_tomorrow"
    SCHEDULE_CHANGED = "schedule_changed"
    HOMEWORK_DUE = "homework_due"
    GRADE_POSTED = "grade_posted"
    ABSENCE = "absence"
    ACADEMIC_YEAR_SETUP = "academic_year_setup"
    SUBMISSION_RECEIVED = "submission_received"
    WORK_REVIEWED = "work_reviewed"
    GENERIC = "generic"

class Notification(Base):
    """
    A single notification for a single user. Shown in the notification bell.
    The emailed flag records whether an email was sent (to avoid sending twice).
    """

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notification_user_unread", "user_id", "is_read"),
        Index("ix_notification_dedup", "user_id", "type", "dedup_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[NotificationType] = mapped_column(
        SAEnum(NotificationType, name="notificationtype", native_enum=False, length=32),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    link: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    dedup_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    emailed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )