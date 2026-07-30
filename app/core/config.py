"""Application configuration via environment variables."""
from functools import lru_cache
from typing import List
from typing_extensions import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL

class Settings(BaseSettings):
    """Settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    PROJECT_NAME: str = "EduPlatform API"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"

    POSTGRES_USER: str = "eduplatform"
    POSTGRES_PASSWORD: str = "eduplatform"
    POSTGRES_HOST: str = "db"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "eduplatform"

    SECRET_KEY: str = Field(default="CHANGE_ME_IN_PRODUCTION_PLEASE_USE_LONG_RANDOM_STRING")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    ALGORITHM: str = "HS256"

    FIRST_SUPERADMIN_EMAIL: str = "admin@eduplatform.local"
    FIRST_SUPERADMIN_PASSWORD: str = "ChangeMe123!"
    FIRST_SUPERADMIN_FULL_NAME: str = "Super Admin"

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "noreply@example.com"
    SMTP_FROM_NAME: str = "EduPlatform"
    SMTP_USE_TLS: bool = True

    PUBLIC_BASE_URL: str = "https://example.com"

    RUN_SCHEDULER: bool = False

    S3_ENDPOINT_URL: str = "http://minio:9000"
    S3_ACCESS_KEY: str = "eduplatform"
    S3_SECRET_KEY: str = "change_me_minio_secret"
    S3_BUCKET: str = "homework"

    S3_PUBLIC_BUCKET: str = "public-media"
    S3_USE_SSL: bool = False
    S3_MAX_UPLOAD_MB: int = 200

    CORS_ORIGINS: Annotated[List[str], NoDecode] = ["*"]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors(cls, v):
        if isinstance(v, str):
            if v.startswith("["):
                import json

                return json.loads(v)
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    @property
    def database_url(self) -> str:
        """Async SQLAlchemy URL (asyncpg driver)."""
        return URL.create(
            "postgresql+asyncpg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_DB,
        ).render_as_string(hide_password=False)

    @property
    def sync_database_url(self) -> str:
        """Sync URL for Alembic."""
        return URL.create(
            "postgresql+psycopg2",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_DB,
        ).render_as_string(hide_password=False)

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
