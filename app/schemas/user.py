"""User and profile Pydantic schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.roles import AdminPermission, UserRole


# ----- Lightweight references nested inside ProfileRead -----


class ClassGroupRef(BaseModel):
    """Minimal info for displaying a student's class on their profile."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    academic_year: str


class SubjectRef(BaseModel):
    """Minimal info for displaying a teacher's subject on their profile."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    short_code: Optional[str] = None
    color: Optional[str] = None


# ----- Profile -----


class ProfileBase(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=32)
    school: Optional[str] = Field(default=None, max_length=255)

    # Student-specific FK (which class is this student in?)
    class_group_id: Optional[int] = None
    # Teacher-specific FK (what subject does this teacher specialize in?)
    subject_id: Optional[int] = None

    # Parent-specific (legacy CSV — kept; ParentChild table is the real link)
    child_ids: Optional[str] = Field(default=None, max_length=255)

    avatar_url: Optional[str] = Field(default=None, max_length=512)
    bio: Optional[str] = Field(default=None, max_length=1024)


class ProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=32)
    school: Optional[str] = Field(default=None, max_length=255)
    class_group_id: Optional[int] = None
    subject_id: Optional[int] = None
    child_ids: Optional[str] = Field(default=None, max_length=255)
    avatar_url: Optional[str] = Field(default=None, max_length=512)
    bio: Optional[str] = Field(default=None, max_length=1024)


class ProfileRead(BaseModel):
    """Profile read schema with nested class_group and subject for display."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    full_name: str
    phone: Optional[str] = None
    school: Optional[str] = None

    class_group_id: Optional[int] = None
    subject_id: Optional[int] = None
    class_group: Optional[ClassGroupRef] = None
    subject_ref: Optional[SubjectRef] = None

    child_ids: Optional[str] = None
    avatar_url: Optional[str] = None
    bio: Optional[str] = None

    created_at: datetime
    updated_at: datetime


# ----- User -----


class UserBase(BaseModel):
    email: EmailStr
    role: UserRole = UserRole.STUDENT
    is_active: bool = True


class UserCreate(UserBase):
    """Admin-only user creation — can set any role.

    class_group_id is only meaningful for students/novices; subject_id is only
    meaningful for teachers. Both are optional — admin may assign them later.
    """

    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=32)
    school: Optional[str] = Field(default=None, max_length=255)
    class_group_id: Optional[int] = None
    subject_id: Optional[int] = None


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    class_group_id: Optional[int] = None
    subject_id: Optional[int] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class UserRead(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_verified: bool
    created_at: datetime
    updated_at: datetime
    profile: Optional[ProfileRead] = None

    # Trial fields (populated for NOVICE users)
    trial_started_at: Optional[datetime] = None
    trial_expires_at: Optional[datetime] = None
    is_trial_active: bool = False
    is_trial_expired: bool = False


class UserWithPermissions(UserRead):
    permissions: List[AdminPermission] = []


class UserListResponse(BaseModel):
    items: List[UserRead]
    total: int
    page: int
    size: int


# ----- Child list (for parent registration) -----


class ChildListItem(BaseModel):
    """Minimal student/novice info shown in the parent registration dropdown."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    class_group: Optional[ClassGroupRef] = None
    school: Optional[str] = None


# ----- Admin permissions -----


class PermissionGrant(BaseModel):
    permissions: List[AdminPermission]


class PermissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    permission: AdminPermission
    granted_at: datetime
    granted_by_id: Optional[int] = None


# ----- Parent-Child link -----


class ParentChildRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int
    child_id: int
    linked_at: datetime
