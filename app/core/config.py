from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "CampusFlow API"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "sqlite:///./campusflow.db"
    AUTO_CREATE_TABLES: bool = True

    SECRET_KEY: str = "dev-only-insecure-secret-key-change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24
    ALLOWED_EMAIL_DOMAIN: str = "vitstudent.ac.in"

    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://127.0.0.1:8000/api/v1/auth/google/callback"

    ORGANIZER_ALLOWLIST_EMAILS: str = ""
    ADMIN_API_KEY: str = "dev-admin-api-key-change-me"

    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = 5

    DISPLAY_TIMEZONE: str = "Asia/Kolkata"
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"
    SHORT_DESCRIPTION_MAX_LENGTH: int = 200

    SEED_ADMIN_EMAIL: str = "admin@vitstudent.ac.in"
    SEED_ADMIN_PASSWORD: str = "AdminChangeMe123!"

    @field_validator("ALLOWED_EMAIL_DOMAIN")
    @classmethod
    def normalize_domain(cls, value: str) -> str:
        return value.strip().lstrip("@").lower()

    @property
    def allowlisted_organizer_emails(self) -> set[str]:
        if not self.ORGANIZER_ALLOWLIST_EMAILS.strip():
            return set()
        return {
            item.strip().lower()
            for item in self.ORGANIZER_ALLOWLIST_EMAILS.split(",")
            if item.strip()
        }

    @property
    def google_client_ids_list(self) -> list[str]:
        if not self.GOOGLE_CLIENT_ID.strip():
            return []
        return [item.strip() for item in self.GOOGLE_CLIENT_ID.split(",") if item.strip()]

    @property
    def cors_origins_list(self) -> list[str]:
        if not self.CORS_ORIGINS.strip():
            return []
        return [item.strip() for item in self.CORS_ORIGINS.split(",") if item.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def upload_path(self) -> Path:
        return Path(self.UPLOAD_DIR)


@lru_cache
def get_settings() -> Settings:
    return Settings()
