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
    grade: Optional[str] = None,
) -> UserListResponse:
    """
    Directory of users with role-based visibility:
      - Admin/Deputy/Superadmin: see everyone
      - Teacher: students, novices, teachers, admins
      - Parent: teachers, admins, and their own linked children
      - Student/Novice: teachers only
    """
    is_admin_tier = current_user.role in (
        UserRole.ADMIN,
        UserRole.DEPUTY_ADMIN,
        UserRole.SUPERADMIN,
    )

    if is_admin_tier:
        # Admins see everyone, respect filters as-is
        items, total = await user_service.list_users(
            db, page=page, size=size, role=role, search=search, grade=grade
        )

    elif current_user.role == UserRole.TEACHER:
        # Teachers see: students, novices, teachers, admins
        allowed_roles = [
            UserRole.STUDENT,
            UserRole.NOVICE,
            UserRole.TEACHER,
            UserRole.ADMIN,
            UserRole.DEPUTY_ADMIN,
            UserRole.SUPERADMIN,
        ]
        if role and role in allowed_roles:
            items, total = await user_service.list_users(
                db, page=page, size=size, role=role, search=search, grade=grade
            )
        elif role and role not in allowed_roles:
            items, total = [], 0
        else:
            items, total = await user_service.list_users(
                db,
                page=page,
                size=size,
                search=search,
                grade=grade,
                roles=allowed_roles,
            )

    elif current_user.role == UserRole.PARENT:
        # Parents see: teachers + admins + their own linked children
        # Step 1: get teachers & admins
        staff_roles = [
            UserRole.TEACHER,
            UserRole.ADMIN,
            UserRole.DEPUTY_ADMIN,
            UserRole.SUPERADMIN,
        ]

        if role and role in staff_roles:
            items, total = await user_service.list_users(
                db, page=page, size=size, role=role, search=search, grade=grade
            )
        elif (
            role
            and role not in staff_roles
            and role not in (UserRole.STUDENT, UserRole.NOVICE)
        ):
            items, total = [], 0
        else:
            # Get linked children IDs
            children = await user_service.get_children_of_parent(db, current_user.id)
            child_ids = [c.id for c in children]

            # If filtering by student/novice role, only show linked children
            if role in (UserRole.STUDENT, UserRole.NOVICE):
                items, total = await user_service.list_users(
                    db,
                    page=page,
                    size=size,
                    role=role,
                    search=search,
                    grade=grade,
                    user_ids=child_ids,
                )
            else:
                # No role filter — combine staff + linked children
                items, total = await user_service.list_users_mixed(
                    db,
                    page=page,
                    size=size,
                    search=search,
                    grade=grade,
                    roles=staff_roles,
                    extra_user_ids=child_ids,
                )

    else:
        # Student / Novice — teachers only
        if role and role != UserRole.TEACHER:
            items, total = [], 0
        else:
            items, total = await user_service.list_users(
                db,
                page=page,
                size=size,
                role=UserRole.TEACHER,
                search=search,
                grade=grade,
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

    # Self — always allowed
    if user.id == current_user.id:
        return user

    # Admins — see everyone
    if is_admin_tier:
        return user

    # Teachers — see students, novices, other teachers, admins
    if current_user.role == UserRole.TEACHER:
        if user.role in (
            UserRole.STUDENT,
            UserRole.NOVICE,
            UserRole.TEACHER,
            UserRole.ADMIN,
            UserRole.DEPUTY_ADMIN,
            UserRole.SUPERADMIN,
        ):
            return user

    # Parents — see teachers, admins, and their own linked children
    if current_user.role == UserRole.PARENT:
        if user.role in (
            UserRole.TEACHER,
            UserRole.ADMIN,
            UserRole.DEPUTY_ADMIN,
            UserRole.SUPERADMIN,
        ):
            return user
        # Check if this user is a linked child
        children = await user_service.get_children_of_parent(db, current_user.id)
        if user.id in [c.id for c in children]:
            return user

    # Students/Novices — see teachers only
    if user.role == UserRole.TEACHER:
        return user

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Not allowed to view this profile",
    )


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
