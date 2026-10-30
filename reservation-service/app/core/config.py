from functools import lru_cache

from pydantic import AnyHttpUrl, Field, PostgresDsn, field_validator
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

    @field_validator("backend_api_url")
    @classmethod
    def backend_origin(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.path not in (None, "/") or any(
            part is not None
            for part in (value.query, value.fragment, value.username, value.password)
        ):
            raise ValueError(
                "must be a backend origin without a path, query, fragment, or credentials"
            )
        return value

    @field_validator("database_url")
    @classmethod
    def reservation_database(cls, value: PostgresDsn) -> PostgresDsn:
        if value.scheme != "postgresql+psycopg":
            raise ValueError("must use PostgreSQL with the psycopg driver (postgresql+psycopg)")
        hosts = value.hosts()
        if len(hosts) != 1 or not hosts[0].get("host"):
            raise ValueError("must include exactly one database host")
        if value.path in (None, "/"):
            raise ValueError("must include a database name")
        if value.fragment is not None:
            raise ValueError("must not include a database URL fragment")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
