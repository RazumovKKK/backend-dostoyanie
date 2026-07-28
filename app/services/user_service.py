"""User-related business logic: creation, lookup, permission handling."""

from datetime import datetime, timezone
from typing import Iterable, Optional

from sqlalchemy import func, or_, select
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
from app.models import AdminPermissionGrant, ClassGroup, ParentChild, Profile, User


# ──────────────────────────────────────────────────────────────────────
#  Standard eager-load options
#  Profile carries class_group + subject refs that ProfileRead serializes,
#  so they must be loaded on the async session to avoid lazy-load errors.
# ──────────────────────────────────────────────────────────────────────

def _user_load_options():
    return [
        selectinload(User.profile).selectinload(Profile.class_group),
        selectinload(User.profile).selectinload(Profile.subject_ref),
        selectinload(User.admin_permissions),
    ]


def _user_profile_only_options():
    """Same as above but without admin_permissions (for list queries)."""
    return [
        selectinload(User.profile).selectinload(Profile.class_group),
        selectinload(User.profile).selectinload(Profile.subject_ref),
    ]


# ──────────────────────────────────────────────────────────────────────
#  Lookup
# ──────────────────────────────────────────────────────────────────────

async def get_user_by_id(db: AsyncSession, user_id: int) -> Optional[User]:
    result = await db.execute(
        select(User).where(User.id == user_id).options(*_user_load_options())
    )
    return result.scalar_one_or_none()


async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    result = await db.execute(
        select(User)
        .where(User.email == email.lower())
        .options(*_user_load_options())
    )
    return result.scalar_one_or_none()


async def authenticate(db: AsyncSession, email: str, password: str) -> Optional[User]:
    user = await get_user_by_email(db, email)
    if not user or not user.is_active:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


# ──────────────────────────────────────────────────────────────────────
#  Listing — keeps the `grade` query param (string) for API compat,
#  but resolves it through a ClassGroup join instead of Profile.grade.
# ──────────────────────────────────────────────────────────────────────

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
    stmt = select(User).options(*_user_profile_only_options())
    count_stmt = select(func.count(User.id))

    # Single role filter
    if role is not None:
        stmt = stmt.where(User.role == role)
        count_stmt = count_stmt.where(User.role == role)
    elif roles is not None:
        stmt = stmt.where(User.role.in_(roles))
        count_stmt = count_stmt.where(User.role.in_(roles))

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
        # Resolve the legacy `grade` string by joining ClassGroup and matching name.
        pattern_grade = f"%{grade.lower()}%"
        if not need_profile_join:
            stmt = stmt.join(Profile, isouter=True)
            count_stmt = count_stmt.join(Profile, isouter=True)
            need_profile_join = True
        stmt = stmt.join(
            ClassGroup, Profile.class_group_id == ClassGroup.id, isouter=True
        ).where(func.lower(ClassGroup.name).like(pattern_grade))
        count_stmt = count_stmt.join(
            ClassGroup, Profile.class_group_id == ClassGroup.id, isouter=True
        ).where(func.lower(ClassGroup.name).like(pattern_grade))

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
    """List users matching ANY of: given roles OR given user IDs.
    Used for parents who need to see staff + their linked children."""

    stmt = select(User).options(*_user_profile_only_options())
    count_stmt = select(func.count(User.id))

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
        if not need_profile_join:
            stmt = stmt.join(Profile, isouter=True)
            count_stmt = count_stmt.join(Profile, isouter=True)
            need_profile_join = True
        stmt = stmt.join(
            ClassGroup, Profile.class_group_id == ClassGroup.id, isouter=True
        ).where(func.lower(ClassGroup.name).like(pattern_grade))
        count_stmt = count_stmt.join(
            ClassGroup, Profile.class_group_id == ClassGroup.id, isouter=True
        ).where(func.lower(ClassGroup.name).like(pattern_grade))

    total = (await db.execute(count_stmt)).scalar_one()
    stmt = stmt.order_by(User.id.desc()).offset((page - 1) * size).limit(size)
    result = await db.execute(stmt)
    return list(result.scalars().unique().all()), total


# ──────────────────────────────────────────────────────────────────────
#  Create / update
# ──────────────────────────────────────────────────────────────────────

async def create_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    full_name: str,
    role: UserRole = UserRole.STUDENT,
    phone: Optional[str] = None,
    school: Optional[str] = None,
    class_group_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    is_active: bool = True,
    auto_grant_admin_defaults: bool = True,
) -> User:
    """Create user + profile. Sets trial_started_at for NOVICE role.
    Grants default permissions for admin-tier roles.

    `class_group_id` is meaningful for students/novices only.
    `subject_id` is meaningful for teachers only.
    Both default to None — admin can assign them later via profile endpoint.
    """
    user = User(
        email=email.lower(),
        hashed_password=hash_password(password),
        role=role,
        is_active=is_active,
    )

    if role == UserRole.NOVICE:
        user.trial_started_at = datetime.now(timezone.utc)

    user.profile = Profile(
        full_name=full_name,
        phone=phone,
        school=school,
        class_group_id=class_group_id,
        subject_id=subject_id,
    )
    db.add(user)
    await db.flush()

    if auto_grant_admin_defaults and role in (
        UserRole.ADMIN,
        UserRole.DEPUTY_ADMIN,
        UserRole.SUPERADMIN,
    ):
        for perm in _default_permissions_for_role(role):
            db.add(AdminPermissionGrant(user_id=user.id, permission=perm))

    await db.commit()
    # Reload with all eager-loaded relations needed for serialization.
    return await get_user_by_id(db, user.id)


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
    class_group_id: Optional[int] = None,
    subject_id: Optional[int] = None,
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
    if user.profile:
        user.profile.class_group_id = class_group_id
        user.profile.subject_id = subject_id

    await db.commit()
    return await get_user_by_id(db, user.id)


async def delete_user(db: AsyncSession, user: User) -> None:
    await db.delete(user)
    await db.commit()


# ──────────────────────────────────────────────────────────────────────
#  Permissions
# ──────────────────────────────────────────────────────────────────────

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
    if user.role == UserRole.SUPERADMIN:
        return True
    if permissions is None:
        permissions = {g.permission for g in user.admin_permissions}
    return permission in permissions


# ──────────────────────────────────────────────────────────────────────
#  Parent-Child linking
# ──────────────────────────────────────────────────────────────────────

async def link_parent_to_children(
    db: AsyncSession,
    parent: User,
    child_ids: list[int],
) -> list[ParentChild]:
    """Link a parent user to one or more child users.
    Validates that each child_id belongs to a student or novice user."""
    links: list[ParentChild] = []
    for child_id in child_ids:
        child = await get_user_by_id(db, child_id)
        if child is None:
            continue
        if child.role not in (UserRole.STUDENT, UserRole.NOVICE):
            continue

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
        .options(*_user_profile_only_options())
    )
    return list(result.scalars().unique().all())


async def list_children_for_registration(
    db: AsyncSession,
    search: Optional[str] = None,
) -> list[User]:
    """List active student/novice users available for parent registration."""
    stmt = (
        select(User)
        .where(User.role.in_([UserRole.STUDENT, UserRole.NOVICE]))
        .where(User.is_active == True)  # noqa: E712
        .options(*_user_profile_only_options())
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
