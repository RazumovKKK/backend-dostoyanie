"""Shared FastAPI dependencies: current user and role/permission guards."""
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.roles import AdminPermission, UserRole
from app.core.security import JWTError, decode_token
from app.db.session import get_db
from app.models import User
from app.services import user_service

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/login",
    auto_error=True,
)


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Resolve the authenticated user from the bearer token."""
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(token)
    except JWTError:
        raise credentials_exc

    if payload.get("type") != "access":
        raise credentials_exc

    sub = payload.get("sub")
    if sub is None:
        raise credentials_exc

    try:
        user_id = int(sub)
    except (TypeError, ValueError):
        raise credentials_exc

    user = await user_service.get_user_by_id(db, user_id)
    if user is None or not user.is_active:
        raise credentials_exc
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed_roles: UserRole):
    """Guard an endpoint by one or more roles."""

    async def _check(user: CurrentUser) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role.value}' is not permitted for this action",
            )
        return user

    return _check


def require_admin_tier():
    """Any admin-tier user (admin / deputy / superadmin)."""
    return require_roles(UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN)

def require_admin_or_teacher():
    """Admin-tier OR teacher — used for schedule mutations."""
    return require_roles(
        UserRole.ADMIN,
        UserRole.DEPUTY_ADMIN,
        UserRole.SUPERADMIN,
        UserRole.TEACHER,
    )
def require_permission(permission: AdminPermission):
    """Require a specific granular permission."""

    async def _check(
        user: CurrentUser,
        db: Annotated[AsyncSession, Depends(get_db)],
    ) -> User:
        if user.role == UserRole.SUPERADMIN:
            return user

        if user.role not in (UserRole.ADMIN, UserRole.DEPUTY_ADMIN):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin role required",
            )

        perms = await user_service.get_user_permissions(db, user)
        if permission not in perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing permission: {permission.value}",
            )
        return user

    return _check


def require_superadmin():
    return require_roles(UserRole.SUPERADMIN)


def require_active_trial_or_full_role():
    """
    Guard for content endpoints: allows access if the user has a full role
    (student, teacher, parent, admin tiers), OR if the user is a novice
    with an active trial. Returns 403 with a descriptive message when
    a novice's trial has expired — the frontend can use this to show
    "buy courses for your children to continue".
    """

    async def _check(user: CurrentUser) -> User:
        if user.role != UserRole.NOVICE:
            return user  # full-role users always pass
        if user.is_trial_active:
            return user  # novice still within trial window
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="trial_expired",
            headers={
                "X-Trial-Expired": "true",
                "X-Trial-Message": "Пробный период истёк. Купите курсы для ваших детей, чтобы продолжить.",
            },
        )

    return _check
