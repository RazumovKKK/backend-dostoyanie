"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import admin, auth, profiles, users, news, trial
from app.core.config import settings
from app.db.init_db import init_db

from fastapi.staticfiles import StaticFiles


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on startup."""
    await init_db()
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    description="Educational platform — Stage 1: backend, DB, auth, profiles",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    docs_url=f"{settings.API_V1_PREFIX}/docs",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory="static"), name="static")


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
    profiles.router, prefix=f"{settings.API_V1_PREFIX}/profiles", tags=["profiles"]
)
app.include_router(
    admin.router, prefix=f"{settings.API_V1_PREFIX}/admin", tags=["admin"]
)

app.include_router(news.router, prefix=f"{settings.API_V1_PREFIX}/news", tags=["news"])

app.include_router(
    trial.router, prefix=f"{settings.API_V1_PREFIX}/registration", tags=["trial & registration"]
)


@app.get("/health")
async def health_check():
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/")
async def root():
    return {
        "name": settings.PROJECT_NAME,
        "docs": f"{settings.API_V1_PREFIX}/docs",
    }
