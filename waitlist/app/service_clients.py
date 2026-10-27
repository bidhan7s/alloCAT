"""Read account-independent resource, booking-policy and allocation API contracts."""

from datetime import datetime
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError

from app.config import Settings
from app.errors import dependency_unavailable, waitlist_error
from app.schemas import parse_time


class ResourceData(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    id: str
    status: Literal["ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED"]
    kind: Literal["ROOM", "EQUIPMENT"]


class BookingRules(BaseModel):
    model_config = ConfigDict(extra="ignore")

    minimum_minutes: StrictInt = Field(alias="minimumDurationMinutes", gt=0)
    maximum_minutes: StrictInt = Field(alias="maximumDurationMinutes", gt=0)
    advance_days: StrictInt = Field(alias="advanceDays", gt=0)


class AvailabilityItem(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    resourceId: str
    isAvailable: StrictBool


async def api_request(
    client: httpx.AsyncClient, method: str, url: str, token: str,
    *, code: str, timeout: float, body: dict | None = None,
) -> httpx.Response:
    try:
        response = await client.request(
            method, url, headers={"Authorization": f"Bearer {token}"},
            json=body, timeout=timeout, follow_redirects=False,
        )
    except httpx.RequestError as exc:
        raise dependency_unavailable(code, "Required service unavailable. Please try again.") from exc
    if response.status_code == 401:
        error = waitlist_error(401, "INVALID_OR_INACTIVE_ACCOUNT", "Please sign in again.")
        error.headers = {"WWW-Authenticate": "Bearer"}
        raise error
    return response


async def check_resource(
    resource_id: int, token: str, client: httpx.AsyncClient, settings: Settings,
) -> None:
    code = "RESOURCE_SERVICE_UNAVAILABLE"
    response = await api_request(
        client, "GET", f"{settings.backend_api_url}/api/v1/resources/{resource_id}", token,
        code=code, timeout=settings.backend_timeout_seconds,
    )
    try:
        body = response.json()
        if (response.status_code == 404 and isinstance(body, dict)
                and isinstance(body.get("detail"), dict)
                and body["detail"].get("code") == "RESOURCE_NOT_FOUND"):
            raise waitlist_error(404, "RESOURCE_NOT_FOUND", "That resource does not exist.")
        if response.status_code != 200:
            raise ValueError("Unexpected resource status")
        resource = ResourceData.model_validate(body)
        if resource.id != str(resource_id):
            raise ValueError("Mismatched resource")
    except (ValueError, ValidationError) as exc:
        raise dependency_unavailable(code, "Resource information is unavailable. Retry.") from exc
    if resource.status != "ACTIVE":
        raise waitlist_error(409, "RESOURCE_UNAVAILABLE", "This resource is not reservable.")


async def fetch_booking_rules(
    token: str, client: httpx.AsyncClient, settings: Settings,
) -> BookingRules:
    code = "BOOKING_RULES_UNAVAILABLE"
    response = await api_request(
        client, "GET", f"{settings.reservation_api_url}/api/v1/reservations/booking-rules", token,
        code=code, timeout=settings.reservation_timeout_seconds,
    )
    try:
        if response.status_code != 200:
            raise ValueError("Unexpected policy status")
        rules = BookingRules.model_validate(response.json())
        if rules.maximum_minutes < rules.minimum_minutes:
            raise ValueError("Inconsistent duration limits")
        return rules
    except (ValueError, ValidationError) as exc:
        raise dependency_unavailable(code, "Booking rules are unavailable. Retry.") from exc


async def check_unavailable(
    resource_id: int, start: datetime, end: datetime,
    token: str, client: httpx.AsyncClient, settings: Settings,
) -> None:
    code = "AVAILABILITY_CHECK_UNAVAILABLE"
    response = await api_request(
        client, "POST", f"{settings.reservation_api_url}/api/v1/reservations/availability", token,
        code=code, timeout=settings.reservation_timeout_seconds,
        body={"resourceIds": [resource_id], "startTime": start.isoformat(), "endTime": end.isoformat()},
    )
    try:
        if response.status_code != 200:
            raise ValueError("Unexpected availability status")
        body = response.json()
        if (not isinstance(body, dict) or parse_time(body.get("startTime")) != start
                or parse_time(body.get("endTime")) != end):
            raise ValueError("Mismatched interval")
        items = body.get("items")
        if not isinstance(items, list) or len(items) != 1:
            raise ValueError("Incomplete availability result")
        item = AvailabilityItem.model_validate(items[0])
        if item.resourceId != str(resource_id):
            raise ValueError("Mismatched resource")
    except (ValueError, ValidationError) as exc:
        raise dependency_unavailable(code, "Availability could not be checked. Retry.") from exc
    if item.isAvailable:
        raise waitlist_error(409, "RESOURCE_ALREADY_AVAILABLE", "This interval is available to book.")
