"""Trusted identity and resource lookups required by reservation endpoints."""

from collections.abc import Callable
from dataclasses import dataclass

from app.modules.reservations.errors import reservation_error
from app.modules.reservations.schemas import ReservationResourceSummary
from app.modules.reservations.service import BookingResource


@dataclass(frozen=True)
class BookingContext:
    """Trusted user identity and a function for looking up resources."""

    user_id: int
    get_resource: Callable[[int], BookingResource | None]


def get_booking_context() -> BookingContext:
    """SCRUM-71 will supply authentication and resource API integration."""
    raise reservation_error(
        503,
        "BOOKING_DEPENDENCIES_UNAVAILABLE",
        "Booking is temporarily unavailable. Please try again later.",
    )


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
