from functools import lru_cache

from pydantic import AnyHttpUrl, Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: PostgresDsn
    backend_api_url: AnyHttpUrl = AnyHttpUrl("http://localhost:8000")
    backend_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    reservation_max_duration_minutes: int = Field(default=120, ge=15)
    reservation_advance_days: int = Field(default=7, ge=1)

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
