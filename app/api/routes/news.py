"News routes: creating news items and fetching the news list."


from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.services import news_service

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
