"""Profile endpoints — view and edit own profile; admins can edit any."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.roles import UserRole
from app.db.session import get_db
from app.models import Profile
from app.schemas.user import ProfileRead, ProfileUpdate
from app.services import user_service

router = APIRouter()


async def _refresh_profile_with_refs(db: AsyncSession, profile: Profile) -> Profile:
    """Refresh profile and its class_group / subject_ref so serialization works."""
    await db.refresh(profile, attribute_names=["class_group", "subject_ref"])
    return profile


@router.get("/me", response_model=ProfileRead)
async def get_my_profile(current_user: CurrentUser) -> Profile:
    if current_user.profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found",
        )
    return current_user.profile


@router.patch("/me", response_model=ProfileRead)
async def update_my_profile(
    payload: ProfileUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Profile:
    profile = current_user.profile
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found"
        )

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)

    await db.commit()
    return await _refresh_profile_with_refs(db, profile)


@router.get("/{user_id}", response_model=ProfileRead)
async def get_user_profile(
    user_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Profile:
    user = await user_service.get_user_by_id(db, user_id)
    if not user or user.profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found"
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
    return user.profile


@router.patch("/{user_id}", response_model=ProfileRead)
async def update_user_profile(
    user_id: int,
    payload: ProfileUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Profile:
    """Admin-only edit of another user's profile."""
    user = await user_service.get_user_by_id(db, user_id)
    if not user or user.profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found"
        )

    if user.id != current_user.id and current_user.role not in (
        UserRole.ADMIN,
        UserRole.DEPUTY_ADMIN,
        UserRole.SUPERADMIN,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can edit other users' profiles",
        )

    profile = user.profile
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)

    await db.commit()
    return await _refresh_profile_with_refs(db, profile)
