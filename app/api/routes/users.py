"""User-directory endpoints available to authenticated users."""

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser
from app.core.roles import UserRole
from app.db.session import get_db
from app.models import User
from app.models.user import ParentChild
from app.schemas.user import UserListResponse, UserRead
from app.services import user_service

router = APIRouter()


@router.get("", response_model=UserListResponse)
async def list_users(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    role: Optional[UserRole] = None,
    search: Optional[str] = None,
) -> UserListResponse:
    """
    Directory of users.

    Non-admin users see only teachers (for the directory) — students/parents
    don't need to see every account. Admin-tier users see everyone.
    """
    if current_user.role not in (
        UserRole.ADMIN,
        UserRole.DEPUTY_ADMIN,
        UserRole.SUPERADMIN,
    ):
        # restrict to teachers for non-admins
        role = UserRole.TEACHER

    items, total = await user_service.list_users(
        db, page=page, size=size, role=role, search=search
    )
    return UserListResponse(
        items=[UserRead.model_validate(u) for u in items],
        total=total,
        page=page,
        size=size,
    )


@router.get("/{user_id}", response_model=UserRead)
async def get_user(
    user_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Fetch a single user. Users may view their own record or any teacher."""
    user = await user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    is_admin_tier = current_user.role in (
        UserRole.ADMIN,
        UserRole.DEPUTY_ADMIN,
        UserRole.SUPERADMIN,
    )
    if (
        not is_admin_tier
        and user.id != current_user.id
        and user.role != UserRole.TEACHER
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not allowed to view this profile",
        )
    return user


@router.get("/{user_id}/parents", response_model=list[UserRead])
async def get_user_parents(
    user_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Get parents linked to a student/novice user.
    Accessible by: the student themselves, admins, and teachers.
    """
    user = await user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    if user.role not in (UserRole.STUDENT, UserRole.NOVICE):
        return []

    is_admin_tier = current_user.role in (
        UserRole.ADMIN,
        UserRole.DEPUTY_ADMIN,
        UserRole.SUPERADMIN,
    )
    is_teacher = current_user.role == UserRole.TEACHER
    is_self = current_user.id == user_id

    if not (is_admin_tier or is_teacher or is_self):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not allowed to view parents",
        )

    result = await db.execute(
        select(User)
        .join(ParentChild, ParentChild.parent_id == User.id)
        .where(ParentChild.child_id == user_id)
        .options(selectinload(User.profile))
    )
    return list(result.scalars().unique().all())
