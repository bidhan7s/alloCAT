"""Obtain resource information through the backend API."""

from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.config import Settings
from app.modules.reservations.errors import reservation_error
from app.modules.reservations.schemas import ReservationResourceSummary


class BookingResourceData(BaseModel):
    """The backend fields needed to apply booking rules."""

    model_config = ConfigDict(strict=True, extra="ignore")

    id: str = Field(pattern=r"^[1-9][0-9]*$", max_length=19)
    status: Literal["ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED"]
    kind: Literal["ROOM", "EQUIPMENT"]


class _ResourceSummaryData(ReservationResourceSummary):
    """Validate display information without requiring a bookable resource."""

    model_config = ConfigDict(strict=True, extra="ignore")

    name: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=120)

    @field_validator("name", "location")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Resource display text must not be blank")
        return value


def resource_service_unavailable() -> HTTPException:
    error = reservation_error(
        503,
        "RESOURCE_SERVICE_UNAVAILABLE",
        "Resource information is unavailable. Please try again.",
    )
    error.detail["retryable"] = True
    error.headers = {"Retry-After": "5"}
    return error


def _fetch_resource_body(
    resource_id: int,
    token: str,
    client: httpx.Client,
    settings: Settings,
) -> dict[str, object] | None:
    """Share HTTP handling; None means a confirmed missing resource only."""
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
        body = response.json()
    except ValueError as exc:
        raise resource_service_unavailable() from exc

    if not isinstance(body, dict) or body.get("id") != str(resource_id):
        raise resource_service_unavailable()
    return body


def fetch_booking_resource(
    resource_id: int,
    token: str,
    client: httpx.Client,
    settings: Settings,
) -> BookingResourceData | None:
    """Obtain the resource fields needed to decide whether booking is allowed."""
    body = _fetch_resource_body(resource_id, token, client, settings)
    if body is None:
        return None
    try:
        return BookingResourceData.model_validate(body)
    except ValidationError as exc:
        raise resource_service_unavailable() from exc


def fetch_resource_summary(
    resource_id: int,
    token: str,
    client: httpx.Client,
    settings: Settings,
) -> ReservationResourceSummary | None:
    """Obtain display information for history, even for inactive resources."""
    body = _fetch_resource_body(resource_id, token, client, settings)
    if body is None:
        return None
    try:
        summary = _ResourceSummaryData.model_validate(body)
    except ValidationError as exc:
        raise resource_service_unavailable() from exc
    return ReservationResourceSummary.model_validate(summary.model_dump())
