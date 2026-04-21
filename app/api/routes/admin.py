"""Admin panel endpoints — user CRUD, role assignment, permission management.

Permission model summary:
  * superadmin — implicit all permissions
  * deputy admin — can manage other admins (grant/revoke permissions) but
    CANNOT create or manage superadmins
  * admin — capabilities depend on what has been explicitly granted
"""

import os
import shutil
from typing import Annotated, List
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, require_admin_tier, require_permission
from app.core.roles import AdminPermission, UserRole
from app.db.session import get_db
from app.models import User
from app.models.user import SchoolNews
from app.schemas.news import NewsCreate, NewsResponse
from app.schemas.user import (
    PermissionGrant,
    UserCreate,
    UserListResponse,
    UserRead,
    UserUpdate,
    UserWithPermissions,
)
from app.services import news_service, user_service

router = APIRouter()


def _is_admin_tier(role: UserRole) -> bool:
    return role in (UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN)


def _ensure_can_act_on(actor: User, target_role: UserRole) -> None:
    """
    Guard that enforces the hierarchy:
      - only superadmin can create/modify/delete superadmins or deputy admins
      - deputy admin can manage regular admins and non-admin roles
      - regular admin (with granted perms) can manage only non-admin roles
    """
    if actor.role == UserRole.SUPERADMIN:
        return

    if actor.role == UserRole.DEPUTY_ADMIN:
        if target_role == UserRole.SUPERADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a superadmin can manage superadmins",
            )
        return

    # Regular admin
    if _is_admin_tier(target_role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Regular admins cannot manage other admin-tier accounts",
        )


# ---------- User listing & lookup (admin view) ----------


@router.get(
    "/users",
    response_model=UserListResponse,
    dependencies=[Depends(require_permission(AdminPermission.VIEW_USERS))],
)
async def admin_list_users(
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    role: UserRole | None = None,
    search: str | None = None,
    grade: str | None = None,  # <-- добавить
) -> UserListResponse:
    items, total = await user_service.list_users(
        db, page=page, size=size, role=role, search=search, grade=grade  # <-- передать
    )
    return UserListResponse(
        items=[UserRead.model_validate(u) for u in items],
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/users/{user_id}",
    response_model=UserWithPermissions,
    dependencies=[Depends(require_permission(AdminPermission.VIEW_USERS))],
)
async def admin_get_user(
    user_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserWithPermissions:
    user = await user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    perms = await user_service.get_user_permissions(db, user)
    data = UserRead.model_validate(user).model_dump()
    return UserWithPermissions(**data, permissions=sorted(perms, key=lambda p: p.value))


"""
@router.get(
    "/users/v1/{user_id}",
    response_model=UserRead,
    dependencies=[Depends(require_permission(AdminPermission.VIEW_USERS))],
)
async def admin_get_user1(
    user_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user = await user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    return user

    perms = await user_service.get_user_permissions(db, user)
    data = UserRead.model_validate(user).model_dump()
    return UserWithPermissions(**data, permissions=sorted(perms, key=lambda p: p.value))

"""
# ---------- Create / update / delete ----------


@router.post(
    "/users",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(AdminPermission.CREATE_USERS))],
)
async def admin_create_user(
    payload: UserCreate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    _ensure_can_act_on(current_user, payload.role)

    existing = await user_service.get_user_by_email(db, payload.email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User with this email already exists",
        )

    user = await user_service.create_user(
        db,
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        role=payload.role,
        phone=payload.phone,
        grade=payload.grade,
        school=payload.school,
        subject=payload.subject,
        is_active=payload.is_active,
    )
    return user


@router.patch(
    "/users/{user_id}",
    response_model=UserRead,
    dependencies=[Depends(require_permission(AdminPermission.EDIT_USERS))],
)
async def admin_update_user(
    user_id: int,
    payload: UserUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user = await user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    # Must be allowed to act on both the current role and the target role
    _ensure_can_act_on(current_user, user.role)
    if payload.role is not None:
        _ensure_can_act_on(current_user, payload.role)
        # Changing role requires ASSIGN_ROLES
        if (
            user.role == UserRole.SUPERADMIN
            and current_user.role != UserRole.SUPERADMIN
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a superadmin can change a superadmin's role",
            )

    # Prevent an actor from deactivating themselves
    if user.id == current_user.id and payload.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate your own account",
        )

    await user_service.update_user(
        db,
        user,
        email=payload.email,
        role=payload.role,
        is_active=payload.is_active,
        password=payload.password,
        grade=payload.grade,
    )

    return await user_service.get_user_by_id(db, user_id)


@router.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_permission(AdminPermission.DELETE_USERS))],
)
async def admin_delete_user(
    user_id: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    user = await user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    if user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own account",
        )

    _ensure_can_act_on(current_user, user.role)
    await user_service.delete_user(db, user)


# ---------- Permission management ----------


@router.get(
    "/permissions",
    response_model=List[str],
    dependencies=[Depends(require_admin_tier())],
)
async def list_available_permissions() -> List[str]:
    """All permission values the system knows about."""
    return [p.value for p in AdminPermission]


@router.get(
    "/users/{user_id}/permissions",
    response_model=List[str],
    dependencies=[Depends(require_permission(AdminPermission.VIEW_USERS))],
)
async def get_user_permissions_endpoint(
    user_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> List[str]:
    user = await user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    perms = await user_service.get_user_permissions(db, user)
    return sorted(p.value for p in perms)


@router.put(
    "/users/{user_id}/permissions",
    response_model=List[str],
    dependencies=[Depends(require_permission(AdminPermission.MANAGE_ADMINS))],
)
async def set_user_permissions_endpoint(
    user_id: int,
    payload: PermissionGrant,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> List[str]:
    """Replace the permission set for an admin-tier user."""
    target = await user_service.get_user_by_id(db, user_id)
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    if target.role not in (UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Permissions can be assigned only to admin-tier users",
        )

    _ensure_can_act_on(current_user, target.role)

    # Guard: non-superadmin cannot grant MANAGE_SUPERADMINS
    if (
        current_user.role != UserRole.SUPERADMIN
        and AdminPermission.MANAGE_SUPERADMINS in payload.permissions
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a superadmin can grant the MANAGE_SUPERADMINS permission",
        )

    new_perms = await user_service.set_user_permissions(
        db, target, payload.permissions, granted_by=current_user
    )
    return sorted(p.value for p in new_perms)


# ---------- Add news of school ----------


@router.post(
    "/add_news",
    response_model=NewsResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(AdminPermission.VIEW_USERS))],
)
async def add_news(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    title: str = Form(...),
    content: str = Form(...),
    image: UploadFile = File(None),  # файл опционален
) -> SchoolNews:
    if current_user.role not in [UserRole.ADMIN, UserRole.SUPERADMIN]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Недостаточно прав для добавления новости",
        )

    # Обработка изображения
    path_to_file = None
    if image and image.filename:
        # Создаем уникальное имя файла
        file_extension = os.path.splitext(image.filename)[1]
        unique_filename = f"{uuid4().hex}{file_extension}"

        # Путь для сохранения (создай папку static/news_images)
        upload_dir = "static/news_images"
        os.makedirs(upload_dir, exist_ok=True)

        file_path = os.path.join(upload_dir, unique_filename)

        # Сохраняем файл
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(image.file, buffer)

        # Сохраняем относительный путь в БД
        path_to_file = f"/static/news_images/{unique_filename}"

    # Создаем новость в БД
    news_data = NewsCreate(title=title, content=content, path_to_file=path_to_file)

    news = await news_service.create_news(
        db=db,
        news_data=news_data,
    )

    return news
