from typing import Iterable, Optional, List

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.user import SchoolNews
from app.schemas.news import NewsCreate

from app.core.roles import (
    DEFAULT_ADMIN_PERMISSIONS,
    DEPUTY_ADMIN_PERMISSIONS,
    SUPERADMIN_PERMISSIONS,
    AdminPermission,
    UserRole,
)
from app.core.security import hash_password, verify_password
from app.models.user import SchoolNews


async def list_news(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
) -> tuple[list[SchoolNews], int]:
    """Получить список всех новостей с пагинацией. Новые сначала."""

    # Подсчёт общего количества
    total = (await db.execute(select(func.count(SchoolNews.id)))).scalar_one()

    # Запрос с сортировкой и пагинацией
    stmt = (
        select(SchoolNews)
        .order_by(SchoolNews.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    result = await db.execute(stmt)

    return list(result.scalars().all()), total


async def get_new_by_id(new_id: int, db: AsyncSession) -> SchoolNews:

    new = await db.execute(select(SchoolNews).where(SchoolNews.id == new_id))
    return new.scalar_one()


async def create_news(db: AsyncSession, news_data: NewsCreate) -> SchoolNews:
    """
    Создать новую новость.
    """
    new_news = SchoolNews(
        title=news_data.title,
        content=news_data.content,
        path_to_file=news_data.path_to_file,  # теперь это путь к файлу
    )

    db.add(new_news)
    await db.commit()
    await db.refresh(new_news)

    return new_news
