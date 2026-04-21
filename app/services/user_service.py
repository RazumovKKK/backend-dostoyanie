"""User-related business logic: creation, lookup, permission handling."""

from datetime import datetime, timezone
from typing import Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.roles import (
    DEFAULT_ADMIN_PERMISSIONS,
    DEPUTY_ADMIN_PERMISSIONS,
    SUPERADMIN_PERMISSIONS,
    AdminPermission,
    UserRole,
)
from app.core.security import hash_password, verify_password
from app.models import AdminPermissionGrant, ParentChild, Profile, User
from app.models.user import NOVICE_TRIAL_DAYS


async def get_user_by_id(db: AsyncSession, user_id: int) -> Optional[User]:
    result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .options(selectinload(User.profile), selectinload(User.admin_permissions))
    )
    return result.scalar_one_or_none()


async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    result = await db.execute(
        select(User)
        .where(User.email == email.lower())
        .options(selectinload(User.profile), selectinload(User.admin_permissions))
    )
    return result.scalar_one_or_none()


async def authenticate(db: AsyncSession, email: str, password: str) -> Optional[User]:
    user = await get_user_by_email(db, email)
    if not user or not user.is_active:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


async def list_users(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    role: Optional[UserRole] = None,
    search: Optional[str] = None,
    grade: Optional[str] = None,
    roles: Optional[list[UserRole]] = None,
    user_ids: Optional[list[int]] = None,
) -> tuple[list[User], int]:
    stmt = select(User).options(selectinload(User.profile))
    count_stmt = select(func.count(User.id))

    # Single role filter
    if role is not None:
        stmt = stmt.where(User.role == role)
        count_stmt = count_stmt.where(User.role == role)
    # Multiple roles filter
    elif roles is not None:
        stmt = stmt.where(User.role.in_(roles))
        count_stmt = count_stmt.where(User.role.in_(roles))

    # Restrict to specific user IDs
    if user_ids is not None:
        if not user_ids:
            return [], 0
        stmt = stmt.where(User.id.in_(user_ids))
        count_stmt = count_stmt.where(User.id.in_(user_ids))

    need_profile_join = False

    if search:
        need_profile_join = True
        pattern = f"%{search.lower()}%"
        stmt = stmt.join(Profile, isouter=True).where(
            (func.lower(User.email).like(pattern))
            | (func.lower(Profile.full_name).like(pattern))
        )
        count_stmt = count_stmt.join(Profile, isouter=True).where(
            (func.lower(User.email).like(pattern))
            | (func.lower(Profile.full_name).like(pattern))
        )

    if grade:
        pattern_grade = f"%{grade.lower()}%"
        if need_profile_join:
            stmt = stmt.where(func.lower(Profile.grade).like(pattern_grade))
            count_stmt = count_stmt.where(func.lower(Profile.grade).like(pattern_grade))
        else:
            stmt = stmt.join(Profile, isouter=True).where(
                func.lower(Profile.grade).like(pattern_grade)
            )
            count_stmt = count_stmt.join(Profile, isouter=True).where(
                func.lower(Profile.grade).like(pattern_grade)
            )

    total = (await db.execute(count_stmt)).scalar_one()
    stmt = stmt.order_by(User.id.desc()).offset((page - 1) * size).limit(size)
    result = await db.execute(stmt)
    return list(result.scalars().unique().all()), total


async def list_users_mixed(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    search: Optional[str] = None,
    grade: Optional[str] = None,
    roles: Optional[list[UserRole]] = None,
    extra_user_ids: Optional[list[int]] = None,
) -> tuple[list[User], int]:
    """
    List users that match ANY of: given roles OR given user IDs.
    Used for parents who need to see staff + their linked children.
    """
    from sqlalchemy import or_

    stmt = select(User).options(selectinload(User.profile))
    count_stmt = select(func.count(User.id))

    # Build OR condition: role in roles OR id in extra_user_ids
    conditions = []
    if roles:
        conditions.append(User.role.in_(roles))
    if extra_user_ids:
        conditions.append(User.id.in_(extra_user_ids))

    if conditions:
        combined = or_(*conditions)
        stmt = stmt.where(combined)
        count_stmt = count_stmt.where(combined)
    else:
        return [], 0

    need_profile_join = False

    if search:
        need_profile_join = True
        pattern = f"%{search.lower()}%"
        stmt = stmt.join(Profile, isouter=True).where(
            (func.lower(User.email).like(pattern))
            | (func.lower(Profile.full_name).like(pattern))
        )
        count_stmt = count_stmt.join(Profile, isouter=True).where(
            (func.lower(User.email).like(pattern))
            | (func.lower(Profile.full_name).like(pattern))
        )

    if grade:
        pattern_grade = f"%{grade.lower()}%"
        if need_profile_join:
            stmt = stmt.where(func.lower(Profile.grade).like(pattern_grade))
            count_stmt = count_stmt.where(func.lower(Profile.grade).like(pattern_grade))
        else:
            stmt = stmt.join(Profile, isouter=True).where(
                func.lower(Profile.grade).like(pattern_grade)
            )
            count_stmt = count_stmt.join(Profile, isouter=True).where(
                func.lower(Profile.grade).like(pattern_grade)
            )

    total = (await db.execute(count_stmt)).scalar_one()
    stmt = stmt.order_by(User.id.desc()).offset((page - 1) * size).limit(size)
    result = await db.execute(stmt)
    return list(result.scalars().unique().all()), total


async def create_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    full_name: str,
    role: UserRole = UserRole.STUDENT,
    phone: Optional[str] = None,
    grade: Optional[str] = None,
    school: Optional[str] = None,
    subject: Optional[str] = None,
    is_active: bool = True,
    auto_grant_admin_defaults: bool = True,
) -> User:
    """Create user + profile. Sets trial_started_at for NOVICE role.
    Grants default permissions for admin-tier roles."""
    user = User(
        email=email.lower(),
        hashed_password=hash_password(password),
        role=role,
        is_active=is_active,
    )

    # Set trial start for novice users
    if role == UserRole.NOVICE:
        user.trial_started_at = datetime.now(timezone.utc)

    user.profile = Profile(
        full_name=full_name,
        phone=phone,
        grade=grade,
        school=school,
        subject=subject,
    )
    db.add(user)
    await db.flush()

    if auto_grant_admin_defaults and role in (
        UserRole.ADMIN,
        UserRole.DEPUTY_ADMIN,
        UserRole.SUPERADMIN,
    ):
        defaults = _default_permissions_for_role(role)
        for perm in defaults:
            db.add(AdminPermissionGrant(user_id=user.id, permission=perm))

    await db.commit()
    await db.refresh(user, attribute_names=["profile", "admin_permissions"])
    return user


def _default_permissions_for_role(role: UserRole) -> set[AdminPermission]:
    if role == UserRole.SUPERADMIN:
        return SUPERADMIN_PERMISSIONS
    if role == UserRole.DEPUTY_ADMIN:
        return DEPUTY_ADMIN_PERMISSIONS
    if role == UserRole.ADMIN:
        return DEFAULT_ADMIN_PERMISSIONS
    return set()


async def update_user(
    db: AsyncSession,
    user: User,
    *,
    email: Optional[str] = None,
    role: Optional[UserRole] = None,
    is_active: Optional[bool] = None,
    password: Optional[str] = None,
    grade: Optional[str] = None,
) -> User:
    if email is not None:
        user.email = email.lower()
    if role is not None and role != user.role:
        user.role = role
        await db.execute(
            AdminPermissionGrant.__table__.delete().where(
                AdminPermissionGrant.user_id == user.id
            )
        )
        for perm in _default_permissions_for_role(role):
            db.add(AdminPermissionGrant(user_id=user.id, permission=perm))
    if is_active is not None:
        user.is_active = is_active
    if password is not None:
        user.hashed_password = hash_password(password)
    if grade is not None and user.profile:
        user.profile.grade = grade

    await db.commit()
    await db.refresh(user, attribute_names=["profile", "admin_permissions"])

    return user


async def delete_user(db: AsyncSession, user: User) -> None:
    await db.delete(user)
    await db.commit()


# ----- Permissions -----


async def get_user_permissions(db: AsyncSession, user: User) -> set[AdminPermission]:
    """Effective permissions for a user (superadmin = all)."""
    if user.role == UserRole.SUPERADMIN:
        return set(AdminPermission)

    result = await db.execute(
        select(AdminPermissionGrant.permission).where(
            AdminPermissionGrant.user_id == user.id
        )
    )
    return {row[0] for row in result.all()}


async def set_user_permissions(
    db: AsyncSession,
    target: User,
    permissions: Iterable[AdminPermission],
    granted_by: User,
) -> list[AdminPermission]:
    """Replace the full permission set on a target user."""
    # Purge existing
    await db.execute(
        AdminPermissionGrant.__table__.delete().where(
            AdminPermissionGrant.user_id == target.id
        )
    )
    new_perms = list(set(permissions))
    for perm in new_perms:
        db.add(
            AdminPermissionGrant(
                user_id=target.id,
                permission=perm,
                granted_by_id=granted_by.id,
            )
        )
    await db.commit()
    return new_perms


def has_permission(
    user: User,
    permission: AdminPermission,
    permissions: Optional[set[AdminPermission]] = None,
) -> bool:
    """Cheap in-memory check when you already loaded permissions."""
    if user.role == UserRole.SUPERADMIN:
        return True
    if permissions is None:
        permissions = {g.permission for g in user.admin_permissions}
    return permission in permissions


# ----- Parent-Child linking -----


async def link_parent_to_children(
    db: AsyncSession,
    parent: User,
    child_ids: list[int],
) -> list[ParentChild]:
    """
    Link a parent user to one or more child users.
    Validates that each child_id belongs to a student or novice user.
    Returns created ParentChild records.
    """
    links: list[ParentChild] = []
    for child_id in child_ids:
        # Validate child exists and is a student/novice
        child = await get_user_by_id(db, child_id)
        if child is None:
            continue  # skip invalid IDs silently
        if child.role not in (UserRole.STUDENT, UserRole.NOVICE):
            continue  # only link to student/novice children

        # Check if link already exists
        existing = await db.execute(
            select(ParentChild).where(
                ParentChild.parent_id == parent.id,
                ParentChild.child_id == child_id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            continue

        link = ParentChild(parent_id=parent.id, child_id=child_id)
        db.add(link)
        links.append(link)

    if links:
        await db.flush()
    return links


async def get_children_of_parent(db: AsyncSession, parent_id: int) -> list[User]:
    """Return all child users linked to a parent."""
    result = await db.execute(
        select(User)
        .join(ParentChild, ParentChild.child_id == User.id)
        .where(ParentChild.parent_id == parent_id)
        .options(selectinload(User.profile))
    )
    return list(result.scalars().unique().all())


async def list_children_for_registration(
    db: AsyncSession,
    search: Optional[str] = None,
) -> list[User]:
    """
    List all student/novice users available for a parent to select
    during registration. Optionally filter by name search.
    """
    stmt = (
        select(User)
        .where(User.role.in_([UserRole.STUDENT, UserRole.NOVICE]))
        .where(User.is_active == True)  # noqa: E712
        .options(selectinload(User.profile))
        .order_by(User.id.desc())
        .limit(200)
    )
    if search:
        pattern = f"%{search.lower()}%"
        stmt = stmt.join(Profile, isouter=True).where(
            func.lower(Profile.full_name).like(pattern)
        )

    result = await db.execute(stmt)
    return list(result.scalars().unique().all())
