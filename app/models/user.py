"""User, Profile, ParentChild, and AdminPermission ORM models."""

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.roles import AdminPermission, UserRole
from app.db.session import Base

# ── Trial duration constant ──────────────────────────────────────────
NOVICE_TRIAL_DAYS = 2


class User(Base):
    """Core user record — identity, credentials, role."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)

    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="userrole", native_enum=False, length=32),
        nullable=False,
        default=UserRole.STUDENT,
    )

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Trial period tracking (set automatically when role == NOVICE)
    trial_started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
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

    profile: Mapped[Optional["Profile"]] = relationship(
        "Profile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    admin_permissions: Mapped[List["AdminPermissionGrant"]] = relationship(
        "AdminPermissionGrant",
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="AdminPermissionGrant.user_id",
    )

    # Parent → children (this user is the parent)
    children_links: Mapped[List["ParentChild"]] = relationship(
        "ParentChild",
        back_populates="parent",
        foreign_keys="ParentChild.parent_id",
        cascade="all, delete-orphan",
    )
    # Child → parents (this user is the child)
    parent_links: Mapped[List["ParentChild"]] = relationship(
        "ParentChild",
        back_populates="child",
        foreign_keys="ParentChild.child_id",
        cascade="all, delete-orphan",
    )

    # ── Trial helpers ────────────────────────────────────────────────

    @property
    def trial_expires_at(self) -> Optional[datetime]:
        """Return the exact expiry datetime, or None if not a novice."""
        if self.role != UserRole.NOVICE or self.trial_started_at is None:
            return None
        return self.trial_started_at + timedelta(days=NOVICE_TRIAL_DAYS)

    @property
    def is_trial_active(self) -> bool:
        """True when the novice still has time left on their trial."""
        exp = self.trial_expires_at
        if exp is None:
            return False
        return datetime.now(timezone.utc) < exp

    @property
    def is_trial_expired(self) -> bool:
        """True when the novice's trial has run out."""
        if self.role != UserRole.NOVICE:
            return False
        exp = self.trial_expires_at
        if exp is None:
            return False
        return datetime.now(timezone.utc) >= exp

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email} role={self.role}>"


class Profile(Base):
    """Personal profile data: full name, contacts, class, subject."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )

    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)


    school: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    class_group_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("class_groups.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    subject_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    class_group: Mapped[Optional["ClassGroup"]] = relationship(
        "ClassGroup", foreign_keys=[class_group_id]
    )
    subject_ref: Mapped[Optional["Subject"]] = relationship(
        "Subject", foreign_keys=[subject_id]
    )

    # Parent-specific
    child_ids: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )  # CSV of user ids

    # Common
    avatar_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    bio: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    user: Mapped["User"] = relationship("User", back_populates="profile")


class ParentChild(Base):
    """
    Many-to-many link between parent users and child (student/novice) users.

    One parent can have many children; one child can have many parents.
    """

    __tablename__ = "parent_children"
    __table_args__ = (
        UniqueConstraint("parent_id", "child_id", name="uq_parent_child"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    child_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    parent: Mapped["User"] = relationship(
        "User", back_populates="children_links", foreign_keys=[parent_id]
    )
    child: Mapped["User"] = relationship(
        "User", back_populates="parent_links", foreign_keys=[child_id]
    )


class AdminPermissionGrant(Base):
    """
    Granular permission grant for admin-role users.

    Superadmins implicitly hold every permission; this table tracks what
    deputy admins and regular admins are explicitly allowed to do.
    """

    __tablename__ = "admin_permissions"
    __table_args__ = (
        UniqueConstraint("user_id", "permission", name="uq_admin_user_permission"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    permission: Mapped[AdminPermission] = mapped_column(
        SAEnum(AdminPermission, name="adminpermission", native_enum=False, length=64),
        nullable=False,
    )
    granted_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship(
        "User", back_populates="admin_permissions", foreign_keys=[user_id]
    )


class SchoolNews(Base):

    __tablename__ = "school_news"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(String(2048), nullable=False)
    path_to_file: Mapped[str] = mapped_column(String(255), nullable=True)  # optional
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )