"""Curriculum topics: tree of themes per (subject, quarter)."""

from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    DateTime, ForeignKey, Integer, String, Text, Index, func, JSON
)
from sqlalchemy.orm import Mapped, mapped_column, relationship,backref

from app.db.session import Base


class CurriculumTopic(Base):
    """
    A node in the topic tree. Tied to a subject and a quarter (an academic_period
    of kind quarter). Nesting is arbitrary: parent_id points to another node of
    the same tree. Root nodes (sections) have parent_id = NULL.

    position is the order among siblings (used for sorting in the tree).
    """

    __tablename__ = "curriculum_topics"
    __table_args__ = (
        Index("ix_topic_subject_quarter", "subject_id", "quarter_id"),
        Index("ix_topic_parent", "parent_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # quarter = academic_periods.id (with kind='quarter')
    quarter_id: Mapped[int] = mapped_column(
        ForeignKey("academic_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # self-reference for the tree
    parent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("curriculum_topics.id", ondelete="CASCADE"), nullable=True, index=True
    )

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # topic attachments: list of {title, url, kind, filename} (files in MinIO / links)
    materials: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default="[]")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # child nodes
    # child nodes
    children: Mapped[List["CurriculumTopic"]] = relationship(
        "CurriculumTopic",
        cascade="all, delete-orphan",
        backref=backref("parent", remote_side=[id]),
        order_by="CurriculumTopic.position",
    )