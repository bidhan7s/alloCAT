"""Bounded HTTP calls for background processing without student tokens.

Queue endpoint implementations belong to SCRUM-86. These adapters define the
SCRUM-98 integration contract and never open another service's database.
"""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.accounts import CurrentAccount
from app.core.config import Settings
from app.modules.reservations.errors import reservation_error
from app.resources import BookingResourceData


class AccountSnapshot(CurrentAccount):
    status: Literal["ACTIVE", "SUSPENDED"]


class QueueEntry(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", populate_by_name=True)

    id: str
    user_id: str = Field(alias="userId")
    resource_id: str = Field(alias="resourceId")
    desired_start: datetime = Field(alias="desiredStart")
    desired_end: datetime = Field(alias="desiredEnd")

    @field_validator("id", "user_id", "resource_id")
    @classmethod
    def database_id(cls, value: str) -> str:
        if not value.isascii() or not value.isdecimal() or value.startswith("0") or not (
            0 < int(value) <= 9223372036854775807
        ):
            raise ValueError("must be a positive bigint decimal string")
        return value

    @field_validator("desired_start", "desired_end", mode="before")
    @classmethod
    def aware_time(cls, value: object) -> datetime:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValueError("must be a timestamp with a UTC offset")
        return value.astimezone(UTC)


class QueueSelection(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", populate_by_name=True)

    operation_id: str = Field(alias="operationId")
    entry: QueueEntry | None


class QueueAcknowledgment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", populate_by_name=True)

    operation_id: str = Field(alias="operationId")
    entry_id: str = Field(alias="entryId")
    offer_id: str = Field(alias="offerId")
    status: Literal["OFFERED"]


def internal_dependency_unavailable() -> HTTPException:
    error = reservation_error(
        503, "INTERNAL_DEPENDENCY_UNAVAILABLE",
        "A required background service is unavailable. Please retry.",
    )
    error.detail["retryable"] = True
    error.headers = {"Retry-After": "5", "Cache-Control": "no-store"}
    return error


def _request(
    client: httpx.Client, settings: Settings, target: Literal["backend", "waitlist"],
    method: str, path: str, *, body: dict | None = None, missing_code: str | None = None,
) -> dict | None:
    if target == "backend":
        token, origin = settings.backend_internal_token, settings.backend_api_url
        timeout = settings.backend_timeout_seconds
    else:
        token, origin = settings.waitlist_internal_token, settings.waitlist_api_url
        timeout = settings.waitlist_timeout_seconds
    if token is None:
        raise internal_dependency_unavailable()
    try:
        response = client.request(
            method, f"{str(origin).rstrip('/')}/api/v1/internal/{path}", json=body,
            headers={"Authorization": f"Service {token.get_secret_value()}"},
            timeout=timeout, follow_redirects=False,
        )
        payload = response.json()
    except (httpx.RequestError, ValueError) as exc:
        raise internal_dependency_unavailable() from exc
    if not isinstance(payload, dict):
        raise internal_dependency_unavailable()
    detail = payload.get("detail")
    if (missing_code is not None and response.status_code == 404
            and isinstance(detail, dict) and detail.get("code") == missing_code):
        return None
    if (target == "waitlist" and response.status_code == 409 and isinstance(detail, dict)
            and isinstance(detail.get("code"), str)
            and detail["code"] in {"OPERATION_CONFLICT", "WAITLIST_ENTRY_NOT_ACTIVE"}):
        # Domain conflicts require reconciliation, not blind retries or sign-out.
        raise reservation_error(409, detail["code"], "The queue operation must be reconciled.")
    if response.status_code != 200:
        # In particular, service 401/403 is not an invalid human session.
        raise internal_dependency_unavailable()
    return payload


def _record_id(value: int) -> str:
    if type(value) is not int or not 0 < value <= 9223372036854775807:
        raise ValueError("must be a positive bigint")
    return str(value)


def fetch_internal_account(
    user_id: int, client: httpx.Client, settings: Settings,
) -> AccountSnapshot | None:
    record_id = _record_id(user_id)
    payload = _request(client, settings, "backend", "GET", f"users/{record_id}",
                       missing_code="ACCOUNT_NOT_FOUND")
    if payload is None:
        return None
    try:
        account = AccountSnapshot.model_validate(payload)
        if account.id != record_id:
            raise ValueError("Mismatched account")
        return account
    except (ValueError, ValidationError) as exc:
        raise internal_dependency_unavailable() from exc


def fetch_internal_resource(
    resource_id: int, client: httpx.Client, settings: Settings,
) -> BookingResourceData | None:
    record_id = _record_id(resource_id)
    payload = _request(client, settings, "backend", "GET", f"resources/{record_id}",
                       missing_code="RESOURCE_NOT_FOUND")
    if payload is None:
        return None
    try:
        resource = BookingResourceData.model_validate(payload)
        if resource.id != record_id:
            raise ValueError("Mismatched resource")
        return resource
    except (ValueError, ValidationError) as exc:
        raise internal_dependency_unavailable() from exc


def select_queue_entry(
    operation_id: UUID, resource_id: int, start: datetime, end: datetime,
    client: httpx.Client, settings: Settings, *, excluded_entry_ids: tuple[int, ...] = (),
) -> QueueEntry | None:
    """Request selection from Waitlist; only a verified 200 entry:null means empty."""
    record_id = _record_id(resource_id)
    if not isinstance(operation_id, UUID) or start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("A UUID operation and timestamps with UTC offsets are required")
    # Compare instants rather than wall times: a repeated local hour may have
    # different UTC offsets even when both datetimes use the same tzinfo object.
    start, end = start.astimezone(UTC), end.astimezone(UTC)
    if end <= start:
        raise ValueError("An ordered interval is required")
    excluded = [_record_id(entry_id) for entry_id in excluded_entry_ids]
    payload = _request(client, settings, "waitlist", "POST", "waitlists/select", body={
        "operationId": str(operation_id), "resourceId": record_id,
        "desiredStart": start.isoformat(), "desiredEnd": end.isoformat(),
        "excludedEntryIds": excluded,
    })
    try:
        selection = QueueSelection.model_validate(payload)
        if selection.operation_id != str(operation_id):
            raise ValueError("Mismatched operation")
        entry = selection.entry
        if entry is not None and (
            entry.resource_id != record_id or entry.desired_start != start
            or entry.desired_end != end or entry.id in excluded
        ):
            raise ValueError("Mismatched queue")
        return entry
    except (ValueError, ValidationError) as exc:
        raise internal_dependency_unavailable() from exc


def acknowledge_queue_offer(
    operation_id: UUID, entry_id: int, offer_id: int, client: httpx.Client, settings: Settings,
) -> QueueAcknowledgment:
    if not isinstance(operation_id, UUID):
        raise ValueError("A UUID operation is required")
    record_id, offer_record_id = _record_id(entry_id), _record_id(offer_id)
    payload = _request(client, settings, "waitlist", "POST", "waitlists/acknowledge", body={
        "operationId": str(operation_id), "entryId": record_id, "offerId": offer_record_id,
    })
    try:
        acknowledgment = QueueAcknowledgment.model_validate(payload)
        if (acknowledgment.operation_id != str(operation_id)
                or acknowledgment.entry_id != record_id
                or acknowledgment.offer_id != offer_record_id):
            raise ValueError("Mismatched acknowledgment")
        return acknowledgment
    except (ValueError, ValidationError) as exc:
        raise internal_dependency_unavailable() from exc
