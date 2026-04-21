"""User and profile Pydantic schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.roles import AdminPermission, UserRole


# ----- Profile -----


class ProfileBase(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=32)
    grade: Optional[str] = Field(default=None, max_length=16)
    school: Optional[str] = Field(default=None, max_length=255)
    subject: Optional[str] = Field(default=None, max_length=128)
    child_ids: Optional[str] = Field(default=None, max_length=255)
    avatar_url: Optional[str] = Field(default=None, max_length=512)
    bio: Optional[str] = Field(default=None, max_length=1024)


class ProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=32)
    grade: Optional[str] = Field(default=None, max_length=16)
    school: Optional[str] = Field(default=None, max_length=255)
    subject: Optional[str] = Field(default=None, max_length=128)
    child_ids: Optional[str] = Field(default=None, max_length=255)
    avatar_url: Optional[str] = Field(default=None, max_length=512)
    bio: Optional[str] = Field(default=None, max_length=1024)


class ProfileRead(ProfileBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime


# ----- User -----


class UserBase(BaseModel):
    email: EmailStr
    role: UserRole = UserRole.STUDENT
    is_active: bool = True


class UserCreate(UserBase):
    """Admin-only user creation — can set any role."""

    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=32)
    grade: Optional[str] = Field(default=None, max_length=16)
    school: Optional[str] = Field(default=None, max_length=255)
    subject: Optional[str] = Field(default=None, max_length=128)


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    grade: Optional[str] = Field(default=None, max_length=16)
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
    grade: Optional[str] = None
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
