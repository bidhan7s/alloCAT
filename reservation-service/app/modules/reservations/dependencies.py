"""Trusted identity and resource lookups required by reservation endpoints."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends

from app.accounts import CurrentAccount
from app.auth import (
    get_backend_client,
    get_bearer_token,
    get_current_account,
    require_student,
)
from app.core.config import Settings, get_settings

from app.modules.reservations.schemas import ReservationResourceSummary
from app.modules.reservations.service import BookingResource
from app.resources import fetch_booking_resource, fetch_resource_summary


@dataclass(frozen=True)
class BookingContext:
    """Trusted user identity and a function for looking up resources."""

    user_id: int
    get_resource: Callable[[int], BookingResource | None]


def get_booking_context(
    account: Annotated[CurrentAccount, Depends(get_current_account)],
    token: Annotated[str, Depends(get_bearer_token)],
    client: Annotated[httpx.Client, Depends(get_backend_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> BookingContext:
    """Book for the verified account using resource information from the API."""
    def get_resource(resource_id: int) -> BookingResource | None:
        resource = fetch_booking_resource(resource_id, token, client, settings)
        if resource is None:
            return None
        return BookingResource(
            id=int(resource.id), status=resource.status, kind=resource.kind,
        )

    return BookingContext(user_id=int(account.id), get_resource=get_resource)


@dataclass(frozen=True)
class CheckInContext:
    """Verified student/admin identity and a lazy resource metadata lookup."""

    user_id: int
    get_resource: Callable[[int], BookingResource | None]


def get_checkin_context(
    account: Annotated[CurrentAccount, Depends(get_current_account)],
    token: Annotated[str, Depends(get_bearer_token)],
    client: Annotated[httpx.Client, Depends(get_backend_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CheckInContext:
    """Defer resource verification until a first scan needs current metadata."""
    def get_resource(resource_id: int) -> BookingResource | None:
        resource = fetch_booking_resource(resource_id, token, client, settings)
        if resource is None:
            return None
        return BookingResource(
            id=int(resource.id), status=resource.status, kind=resource.kind,
        )

    return CheckInContext(user_id=int(account.id), get_resource=get_resource)


@dataclass(frozen=True)
class PersonalReservationsContext:
    """Verified active student identity and a resource summary lookup.

    The lookup returns None for a confirmed missing resource and raises a
    retryable service error for an unavailable resource API.
    """

    user_id: int
    get_resource: Callable[[int], ReservationResourceSummary | None]


def get_personal_reservations_context(
    account: Annotated[CurrentAccount, Depends(require_student)],
    token: Annotated[str, Depends(get_bearer_token)],
    client: Annotated[httpx.Client, Depends(get_backend_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PersonalReservationsContext:
    """Provide the verified student's identity and current resource summaries."""
    def get_resource(resource_id: int) -> ReservationResourceSummary | None:
        return fetch_resource_summary(resource_id, token, client, settings)

    return PersonalReservationsContext(
        user_id=int(account.id), get_resource=get_resource,
    )


@dataclass(frozen=True)
class CancellationContext:
    """Verified active student identity required for cancellation."""

    user_id: int


def get_cancellation_context(
    account: Annotated[CurrentAccount, Depends(require_student)],
) -> CancellationContext:
    """Provide the verified student's identity for cancellation."""
    return CancellationContext(user_id=int(account.id))
