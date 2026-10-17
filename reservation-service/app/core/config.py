from pydantic import Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: PostgresDsn
    reservation_max_duration_minutes: int = Field(default=120, ge=15)
    reservation_advance_days: int = Field(default=7, ge=1)

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )
