"""Verify accounts through the backend current-user API."""

from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.config import Settings
from app.modules.reservations.errors import reservation_error


class CurrentAccount(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    id: str = Field(pattern=r"^[1-9][0-9]*$", max_length=19)
    role: Literal["student", "administrator"]

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if int(value) > 9223372036854775807:
            raise ValueError("Account ID exceeds the database limit")
        return value


def account_check_unavailable() -> HTTPException:
    error = reservation_error(
        503,
        "ACCOUNT_CHECK_UNAVAILABLE",
        "Your account could not be verified. Please try again.",
    )
    error.detail["retryable"] = True
    error.headers = {"Retry-After": "5"}
    return error


def fetch_current_account(
    token: str,
    client: httpx.Client,
    settings: Settings,
) -> CurrentAccount:
    url = (
        f"{str(settings.backend_api_url).rstrip('/')}"
        "/api/v1/users/me"
    )

    try:
        response = client.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=settings.backend_timeout_seconds,
            follow_redirects=False,
        )
    except httpx.RequestError as exc:
        raise account_check_unavailable() from exc

    if response.status_code == 401:
        error = reservation_error(
            401,
            "INVALID_OR_INACTIVE_ACCOUNT",
            "Please sign in again.",
        )
        error.headers = {"WWW-Authenticate": "Bearer"}
        raise error

    if response.status_code != 200:
        raise account_check_unavailable()

    try:
        return CurrentAccount.model_validate(response.json())
    except (ValueError, ValidationError) as exc:
        raise account_check_unavailable() from exc