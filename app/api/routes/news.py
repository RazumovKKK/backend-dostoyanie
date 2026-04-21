"Роутеры относящиеся к новостям, добавление и получение списка новостей"

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.roles import UserRole
from app.db.session import get_db
from app.schemas.user import UserListResponse, UserRead
from app.services import news_service
from app.models.user import SchoolNews

router = APIRouter()


@router.get("/news")
async def get_news(
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    news, total = await news_service.list_news(db, page, size)

    return {
        "items": news,
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size,
    }


@router.get("/news/{news_id}")
async def get_new_by_id(db: AsyncSession = Depends(get_db), new_id: int = None):
    new = await news_service.get_new_by_id(new_id, db)
    return new
