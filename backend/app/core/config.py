from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://allocat:allocat_dev_only@localhost:5432/allocat"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    jwt_secret: str | None = None
    reservation_advance_days: int = 7
    reservation_max_duration_minutes: int = 120
    reservation_api_url: AnyHttpUrl = AnyHttpUrl("http://localhost:8002")
    reservation_timeout_seconds: float = Field(default=2.0, gt=0, le=30, allow_inf_nan=False)
    catalog_availability_source: Literal["backend", "reservation_service"] = "backend"
    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"), env_file_encoding="utf-8", extra="ignore"
    )

    @field_validator("reservation_api_url")
    @classmethod
    def reservation_origin(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.path not in (None, "/") or any((
            value.query, value.fragment, value.username, value.password,
        )):
            raise ValueError("must be a service origin without a path, query, fragment, or credentials")
        return value

    def require_jwt_secret(self) -> str:
        if self.jwt_secret is None or len(self.jwt_secret.encode("utf-8")) < 32:
            raise RuntimeError("JWT_SECRET must contain at least 32 random bytes")
        return self.jwt_secret


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
