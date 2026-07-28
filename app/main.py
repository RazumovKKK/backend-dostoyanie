"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    admin,
    auth,
    news,
    profiles,
    schedule,
    trial,
    users,
    gradebook,
    academic,
    notifications,
    curriculum,
    media,
)
from app.core.config import settings
from app.db.init_db import init_db
from app.scheduler import start_scheduler
from app.services.storage_service import ensure_bucket
from app.api import footer

import logging

logger = logging.getLogger("startup")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on startup."""
    await init_db()
    try:
        await ensure_bucket()                               # private homework bucket
        await ensure_bucket(settings.S3_PUBLIC_BUCKET)      # public bucket: news / footer
    except Exception:  # noqa: BLE001 — MinIO hiccup at boot shouldn't take the API down
        logger.exception("Could not reach MinIO / ensure bucket exists at startup")
    await start_scheduler()   # starts only if RUN_SCHEDULER=true
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    description="Educational platform — Stage 1: backend, DB, auth, profiles, schedule",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    docs_url=f"{settings.API_V1_PREFIX}/docs",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix=f"{settings.API_V1_PREFIX}/auth", tags=["auth"])
app.include_router(
    users.router, prefix=f"{settings.API_V1_PREFIX}/users", tags=["users"]
)
app.include_router(
    curriculum.router,
    prefix=f"{settings.API_V1_PREFIX}/curriculum",
    tags=["curriculum"],
)
app.include_router(
    profiles.router, prefix=f"{settings.API_V1_PREFIX}/profiles", tags=["profiles"]
)
app.include_router(
    admin.router, prefix=f"{settings.API_V1_PREFIX}/admin", tags=["admin"]
)
app.include_router(news.router, prefix=f"{settings.API_V1_PREFIX}/news", tags=["news"])
app.include_router(
    trial.router,
    prefix=f"{settings.API_V1_PREFIX}/registration",
    tags=["trial & registration"],
)
app.include_router(
    schedule.router,
    prefix=f"{settings.API_V1_PREFIX}/schedule",
    tags=["schedule"],
)
app.include_router(
    gradebook.router,
    prefix=f"{settings.API_V1_PREFIX}/gradebook",
    tags=["gradebook"],
)
app.include_router(
    academic.router,
    prefix=f"{settings.API_V1_PREFIX}/academic",
    tags=["academic"],
)
app.include_router(
    notifications.router,
    prefix=f"{settings.API_V1_PREFIX}/notifications",
    tags=["notifications"],
)
app.include_router(
    footer.router,
    prefix=settings.API_V1_PREFIX,
    tags=["footer"]
)
app.include_router(
    media.router,
    prefix=settings.API_V1_PREFIX,
    tags=["media"],
)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/")
async def root():
    return {
        "name": settings.PROJECT_NAME,
        "docs": f"{settings.API_V1_PREFIX}/docs",
    }
