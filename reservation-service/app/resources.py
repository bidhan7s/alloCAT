"""Obtain resource information through the backend API."""

from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.modules.reservations.errors import reservation_error


class BookingResourceData(BaseModel):
    """The backend fields needed to apply booking rules."""

    model_config = ConfigDict(strict=True, extra="ignore")

    id: str = Field(pattern=r"^[1-9][0-9]*$", max_length=19)
    status: Literal["ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED"]
    kind: Literal["ROOM", "EQUIPMENT"]


def resource_service_unavailable() -> HTTPException:
    error = reservation_error(
        503,
        "RESOURCE_SERVICE_UNAVAILABLE",
        "Resource information is unavailable. Please try again.",
    )
    error.detail["retryable"] = True
    error.headers = {"Retry-After": "5"}
    return error


def fetch_booking_resource(
    resource_id: int,
    token: str,
    client: httpx.Client,
    settings: Settings,
) -> BookingResourceData | None:
    """Return None only when the backend confirms the resource is missing."""
    url = (
        f"{str(settings.backend_api_url).rstrip('/')}"
        f"/api/v1/resources/{resource_id}"
    )

    try:
        response = client.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=settings.backend_timeout_seconds,
            follow_redirects=False,
        )
    except httpx.RequestError as exc:
        raise resource_service_unavailable() from exc

    if response.status_code == 401:
        error = reservation_error(
            401,
            "INVALID_OR_INACTIVE_ACCOUNT",
            "Please sign in again.",
        )
        error.headers = {"WWW-Authenticate": "Bearer"}
        raise error

    if response.status_code == 404:
        try:
            body = response.json()
        except ValueError as exc:
            raise resource_service_unavailable() from exc
        if (
            isinstance(body, dict)
            and isinstance(body.get("detail"), dict)
            and body["detail"].get("code") == "RESOURCE_NOT_FOUND"
        ):
            return None
        raise resource_service_unavailable()

    if response.status_code != 200:
        raise resource_service_unavailable()

    try:
        resource = BookingResourceData.model_validate(response.json())
    except (ValueError, ValidationError) as exc:
        raise resource_service_unavailable() from exc

    if resource.id != str(resource_id):
        raise resource_service_unavailable()
    return resource
