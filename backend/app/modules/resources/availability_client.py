"""Read complete batch availability results through the Reservation-service API."""

from collections.abc import Generator, Sequence
from datetime import UTC, datetime
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, StrictBool, StrictStr, field_validator

from app.core.config import Settings, get_settings
from app.modules.auth.errors import auth_error


BATCH_SIZE = 500
MAX_RESOURCE_ID = 9223372036854775807


class _AvailabilityItem(BaseModel):
    resource_id: StrictStr = Field(alias="resourceId", min_length=1, max_length=19)
    is_available: StrictBool = Field(alias="isAvailable")

    @field_validator("resource_id")
    @classmethod
    def canonical_id(cls, value: str) -> str:
        if (
            not value.isascii() or not value.isdecimal() or value.startswith("0")
            or int(value) > MAX_RESOURCE_ID
        ):
            raise ValueError("must be a canonical positive bigint ID")
        return value


class _AvailabilityBatch(BaseModel):
    start_time: AwareDatetime = Field(alias="startTime")
    end_time: AwareDatetime = Field(alias="endTime")
    items: list[_AvailabilityItem] = Field(max_length=BATCH_SIZE)

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def iso_timestamp(cls, value: object) -> datetime:
        if not isinstance(value, str):
            raise ValueError("must be an ISO 8601 timestamp string")
        instant = datetime.fromisoformat(value)
        if instant.utcoffset() is None:
            raise ValueError("must include a UTC offset")
        try:
            return instant.astimezone(UTC)
        except OverflowError:
            raise ValueError("must be representable in UTC") from None


def availability_unavailable() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={
            "code": "AVAILABILITY_CHECK_UNAVAILABLE",
            "message": "Availability could not be checked. Please try again.",
            "fieldErrors": [], "retryable": True,
        },
        headers={"Retry-After": "5", "Cache-Control": "no-store"},
    )


def get_reservation_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Generator[httpx.Client, None, None]:
    """Reuse one HTTP client for an incoming request, closing it afterward."""
    with httpx.Client(
        timeout=settings.reservation_timeout_seconds, follow_redirects=False,
    ) as client:
        yield client


def fetch_unavailable_resource_ids(
    resource_ids: Sequence[int],
    *,
    start_time: datetime,
    end_time: datetime,
    token: str,
    client: httpx.Client,
    settings: Settings,
) -> frozenset[int]:
    """Check validated catalog IDs/window; fail without returning partial batches."""
    ids = list(dict.fromkeys(resource_ids))
    if not ids:
        return frozenset()
    if start_time.utcoffset() is None or end_time.utcoffset() is None or end_time <= start_time:
        raise ValueError("availability requires an ordered, timezone-aware interval")
    start, end = start_time.astimezone(UTC), end_time.astimezone(UTC)
    url = f"{str(settings.reservation_api_url).rstrip('/')}/api/v1/reservations/availability"
    blocked: set[int] = set()

    for offset in range(0, len(ids), BATCH_SIZE):
        batch_ids = ids[offset:offset + BATCH_SIZE]
        try:
            response = client.post(
                url,
                json={
                    "resourceIds": batch_ids,
                    "startTime": start.isoformat(), "endTime": end.isoformat(),
                },
                headers={"Authorization": f"Bearer {token}"},
                timeout=settings.reservation_timeout_seconds,
                follow_redirects=False,
            )
        except httpx.RequestError as exc:
            raise availability_unavailable() from exc

        if response.status_code == 401:
            raise auth_error(401, "INVALID_TOKEN", "Please sign in again.")
        if response.status_code != 200:
            raise availability_unavailable()

        try:
            result = _AvailabilityBatch.model_validate(response.json())
        except ValueError as exc:
            raise availability_unavailable() from exc
        returned_ids = [int(item.resource_id) for item in result.items]
        if (
            result.start_time != start or result.end_time != end
            or len(returned_ids) != len(set(returned_ids))
            or set(returned_ids) != set(batch_ids)
        ):
            raise availability_unavailable()
        blocked.update(int(item.resource_id) for item in result.items if not item.is_available)

    return frozenset(blocked)
