import os

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.user import SchoolNews
from app.schemas.news import NewsCreate

from app.models.user import SchoolNews


async def list_news(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
) -> tuple[list[SchoolNews], int]:
    """Get the paginated list of all news. Newest first."""

    # count the total
    total = (await db.execute(select(func.count(SchoolNews.id)))).scalar_one()

    # query with sorting and pagination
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
    Create a new news item.
    """
    new_news = SchoolNews(
        title=news_data.title,
        content=news_data.content,
        path_to_file=news_data.path_to_file,  # this is now a file path
    )

    db.add(new_news)
    await db.commit()
    await db.refresh(new_news)

    return new_news


async def delete_news(db: AsyncSession, news_id: int) -> bool:
    """
    Delete a news item by id. Also removes the attached image from disk if
    present. Returns False if the item does not exist.
    """
    news = (
        await db.execute(select(SchoolNews).where(SchoolNews.id == news_id))
    ).scalar_one_or_none()
    if news is None:
        return False

    # Remove the attached image. New images live in MinIO
    # (path_to_file like "/api/v1/media/news/..."), old ones on disk
    # (legacy "static/news_images/..."). Do not block record deletion if
    # the file is already gone.
    path = news.path_to_file
    if path:
        media_prefix = "/api/v1/media/"
        if path.startswith(media_prefix):
            from app.core.config import settings
            from app.services import storage_service
            key = path[len(media_prefix):]
            try:
                await storage_service.delete_object(key, bucket=settings.S3_PUBLIC_BUCKET)
            except Exception:  # noqa: BLE001 — the object may no longer exist
                pass
        else:
            file_path = os.path.join("/app", path)
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
            except OSError:
                pass

    await db.delete(news)
    await db.commit()
    return True
