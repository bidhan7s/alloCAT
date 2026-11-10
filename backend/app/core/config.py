from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://allocat:allocat_dev_only@localhost:5432/allocat"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    jwt_secret: str | None = None
    backend_internal_token: SecretStr | None = None
    reservation_advance_days: int = 7
    reservation_max_duration_minutes: int = 120
    reservation_api_url: AnyHttpUrl = AnyHttpUrl("http://localhost:8002")
    reservation_timeout_seconds: float = Field(default=2.0, gt=0, le=30, allow_inf_nan=False)
    catalog_availability_source: Literal["backend", "reservation_service"] = "backend"
    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"), env_file_encoding="utf-8", extra="ignore",
        hide_input_in_errors=True,
    )

    @field_validator("backend_internal_token", mode="before")
    @classmethod
    def internal_token(cls, value: object) -> object:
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
    def distinct_signing_secret(self) -> "Settings":
        if (self.backend_internal_token is not None
                and self.backend_internal_token.get_secret_value() == self.jwt_secret):
            raise ValueError("The internal credential must differ from JWT_SECRET")
        return self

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
