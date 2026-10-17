"""Information that must be supplied before creating a booking."""

from collections.abc import Callable
from dataclasses import dataclass

from app.modules.reservations.errors import reservation_error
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