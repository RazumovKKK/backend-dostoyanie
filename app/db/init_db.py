"""Database initialization — create tables and bootstrap the first superadmin."""
import logging

from sqlalchemy import select

from app.core.config import settings
from app.core.roles import UserRole
from app.db.session import AsyncSessionLocal, Base, engine
from app.models import User  # noqa: F401 — ensure models are imported for metadata
from app.services import user_service

logger = logging.getLogger(__name__)


async def init_db() -> None:
    """
    Create tables (idempotent) and seed the first superadmin if no users exist.

    In production you would run Alembic migrations instead of `create_all`.
    We keep `create_all` as a safety net so the app works out-of-the-box.
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).limit(1))
        if result.scalar_one_or_none() is not None:
            logger.info("Users already exist — skipping superadmin bootstrap.")
            return

        logger.warning(
            "No users found. Creating bootstrap superadmin %s",
            settings.FIRST_SUPERADMIN_EMAIL,
        )
        await user_service.create_user(
            db,
            email=settings.FIRST_SUPERADMIN_EMAIL,
            password=settings.FIRST_SUPERADMIN_PASSWORD,
            full_name=settings.FIRST_SUPERADMIN_FULL_NAME,
            role=UserRole.SUPERADMIN,
            is_active=True,
        )
        logger.warning(
            "Superadmin created. CHANGE THE DEFAULT PASSWORD IMMEDIATELY."
        )
