from functools import lru_cache
from typing import Literal

from pydantic import (
    AnyHttpUrl, Field, SecretStr, TypeAdapter, ValidationError, field_validator, model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.exc import ArgumentError
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://allocat:allocat_dev_only@localhost:5432/allocat"
    backend_api_url: str = "http://localhost:8000"
    backend_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    reservation_api_url: str = "http://localhost:8002"
    reservation_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    internal_token: SecretStr | None = None
    reservation_internal_token: SecretStr | None = Field(
        default=None, validation_alias="RESERVATION_INTERNAL_TOKEN",
    )

    model_config = SettingsConfigDict(
        env_prefix="WAITLIST_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )

    @field_validator("internal_token", "reservation_internal_token", mode="before")
    @classmethod
    def validate_internal_token(cls, value: object) -> object:
        if value is None or value == "":
            return None
        token = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(token, str) or not 32 <= len(token) <= 128 or any(
            character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for character in token
        ):
            raise ValueError("must contain 32–128 URL-safe random characters")
        return value

    @model_validator(mode="after")
    def distinct_credentials(self) -> "Settings":
        if (self.internal_token is not None and self.reservation_internal_token is not None
                and self.internal_token.get_secret_value()
                == self.reservation_internal_token.get_secret_value()):
            raise ValueError("Internal service credentials must be distinct")
        return self

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        try:
            url = make_url(value)
        except ArgumentError as exc:
            raise ValueError("must be a valid PostgreSQL connection URL") from exc
        if url.drivername != "postgresql+psycopg":
            raise ValueError("must use PostgreSQL with the psycopg driver")
        if not url.host or not url.database:
            raise ValueError("must include a database host and database name")
        return value

    @field_validator("backend_api_url", "reservation_api_url")
    @classmethod
    def validate_backend_api_url(cls, value: str) -> str:
        try:
            url = TypeAdapter(AnyHttpUrl).validate_python(value)
        except ValidationError as exc:
            raise ValueError("must be an absolute HTTP or HTTPS URL") from exc
        if (url.path not in {"", "/"} or url.query or url.fragment
                or url.username or url.password):
            raise ValueError("must be a backend origin without a path, query, or fragment")
        return str(url).rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
