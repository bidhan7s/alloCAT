"""Trusted identity and resource lookups required by reservation endpoints."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends

from app.accounts import CurrentAccount
from app.auth import get_backend_client, get_bearer_token, get_current_account
from app.core.config import Settings, get_settings

from app.modules.reservations.errors import reservation_error
from app.modules.reservations.schemas import ReservationResourceSummary
from app.modules.reservations.service import BookingResource
from app.resources import fetch_booking_resource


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
class PersonalReservationsContext:
    """Verified active student identity and a resource summary lookup.

    The lookup returns None for a confirmed missing resource and raises a
    retryable service error for an unavailable resource API.
    """

    user_id: int
    get_resource: Callable[[int], ReservationResourceSummary | None]


def get_personal_reservations_context() -> PersonalReservationsContext:
    """SCRUM-71 will supply current-student checks and resource API integration."""
    raise reservation_error(
        503,
        "PERSONAL_RESERVATIONS_DEPENDENCIES_UNAVAILABLE",
        "Personal reservations are temporarily unavailable. Please try again later.",
    )
