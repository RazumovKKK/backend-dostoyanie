"""Footer content endpoints.

GET  /footer          - public (any authenticated user), footer content
PUT  /footer          - admin only, overwrites the content
POST /uploads/image   - admin only, file -> {url}
"""
import io
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.roles import UserRole
from app.db.session import get_db
from app.models.footer import FooterContent
from app.schemas.footer import FooterRead, FooterUpdate, UploadedFile
from app.services import storage_service

router = APIRouter()

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_BYTES = 5 * 1024 * 1024  # 5 MB


def _is_admin(user) -> bool:
    return user.role in (UserRole.ADMIN, UserRole.DEPUTY_ADMIN, UserRole.SUPERADMIN)


def _assert_admin(user):
    if not _is_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав.")


async def _get_or_create(db: AsyncSession) -> FooterContent:
    row = await db.get(FooterContent, 1)
    if row is None:
        row = FooterContent(id=1, contacts={}, photos=[])
        db.add(row)
        await db.flush()
    return row


@router.get("/footer", response_model=FooterRead)
async def get_footer(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    row = await _get_or_create(db)
    await db.commit()
    return FooterRead(
        contacts=row.contacts or {},
        photos=row.photos or [],
        updated_at=row.updated_at,
    )


@router.put("/footer", response_model=FooterRead)
async def update_footer(
    payload: FooterUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    _assert_admin(current_user)
    row = await _get_or_create(db)
    row.contacts = payload.contacts.model_dump()
    row.photos = [p.model_dump() for p in payload.photos]
    await db.commit()
    await db.refresh(row)
    return FooterRead(contacts=row.contacts, photos=row.photos, updated_at=row.updated_at)


@router.post("/uploads/image", response_model=UploadedFile)
async def upload_image(
    current_user: CurrentUser,
    file: UploadFile = File(...),
):
    _assert_admin(current_user)

    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Недопустимый тип файла")

    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Файл больше 5 МБ")

    # Store in object storage (MinIO) so it survives deploys. Served
    # publicly via /api/v1/media/... (keys prefixed with "footer/").
    content_type = file.content_type or "application/octet-stream"
    key = storage_service.build_key("footer", current_user.id, file.filename)
    await storage_service.upload_fileobj(
        key=key, fileobj=io.BytesIO(data), content_type=content_type,
        bucket=settings.S3_PUBLIC_BUCKET,
    )
    return UploadedFile(url=f"/api/v1/media/{key}")