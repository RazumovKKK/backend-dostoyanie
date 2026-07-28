"""Auth-related Pydantic schemas."""
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field

from app.core.roles import UserRole


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TokenRefresh(BaseModel):
    refresh_token: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class RegisterRequest(BaseModel):
    """Public self-registration payload.

    `class_group_id` is for students/novices (which class they're in);
    `subject_id` is for teachers (their specialization). Both optional —
    an admin can assign them later via the profile endpoint.
    """

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    role: UserRole = UserRole.STUDENT
    phone: Optional[str] = Field(default=None, max_length=32)
    school: Optional[str] = Field(default=None, max_length=255)
    class_group_id: Optional[int] = None
    subject_id: Optional[int] = None

    # Parent registration: list of child user IDs to link
    child_ids: Optional[List[int]] = Field(
        default=None,
        description="List of student/novice user IDs to link as children (parent role only)",
    )


class TokenPayload(BaseModel):
    sub: str
    exp: int
    type: str
