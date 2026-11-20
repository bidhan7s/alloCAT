"""Preserve the existing booking API's request and response formats."""

from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, StrictInt
from pydantic.alias_generators import to_camel

if TYPE_CHECKING:
    from app.models import Reservation

# Reject IDs that cannot fit in PostgreSQL's bigint columns.
MAX_RESOURCE_ID = 9223372036854775807


class BookingRulesResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    minimum_duration_minutes: int
    maximum_duration_minutes: int
    advance_days: int
    maximum_account_reservations: int = Field(description=(
        "Maximum ongoing/upcoming reservations per account across all resources, "
        "for students and administrators. Count CONFIRMED/ACTIVE records with "
        "endTime strictly after current server time, including different booking dates."
    ))


def _iso_string(value: object) -> object:
    """Accept ISO timestamp strings without coercing numbers into timestamps."""
    if isinstance(value, datetime):
        return value  # Allow internal/test construction with datetime objects.
    if not isinstance(value, str):
        raise ValueError("must be an ISO 8601 timestamp string")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        # The booking service separately rejects timestamps without a UTC offset.
        raise ValueError("must be an ISO 8601 timestamp string") from None


IsoDateTime = Annotated[datetime, BeforeValidator(_iso_string)]


class ReservationCreateBody(BaseModel):
    """Validate the request shape before the service applies booking rules."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    # StrictInt rejects booleans, floats, and strings instead of converting them.
    resource_id: StrictInt = Field(alias="resourceId", gt=0, le=MAX_RESOURCE_ID)
    start_time: IsoDateTime = Field(alias="startTime")
    end_time: IsoDateTime = Field(alias="endTime")


class ReservationCreated(BaseModel):
    """Describe the existing 201 response, with camelCase keys and string IDs."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    user_id: str
    resource_id: str
    start_time: datetime
    end_time: datetime
    status: str
    created_at: datetime


class ReservationCancelled(BaseModel):
    """Describe a successful cancellation with its recorded release time."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    status: Literal["CANCELLED"]
    cancelled_at: AwareDatetime
    released_at: AwareDatetime


class OfferDetails(BaseModel):
    """Current owned offer information; reading it does not authorize a claim."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    resource_id: str
    status: Literal["PENDING", "CLAIMED", "DECLINED", "EXPIRED", "INVALIDATED"]
    start_time: AwareDatetime
    end_time: AwareDatetime
    ready_at: AwareDatetime
    expires_at: AwareDatetime
    leave_requested_at: AwareDatetime | None
    server_time: AwareDatetime


class PendingOfferItem(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    offer_id: str
    waitlist_entry_id: str
    start_time: AwareDatetime
    end_time: AwareDatetime
    expires_at: AwareDatetime


class PersonalOffersResponse(BaseModel):
    items: list[PendingOfferItem]


class ReservationCheckInBody(BaseModel):
    """Accept scanned text; room identity and eligibility belong to the service."""

    model_config = ConfigDict(extra="forbid")

    qr_payload: str = Field(alias="qrPayload", strict=True, max_length=24)


class ReservationCheckedIn(BaseModel):
    """A successful first scan or acknowledgement of a previous check-in."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    status: Literal["ACTIVE", "COMPLETED", "EXPIRED"]
    checked_in_at: AwareDatetime


class ReservationResourceSummary(BaseModel):
    """Resource API information displayed alongside reservation history."""

    id: str
    name: str
    kind: Literal["ROOM", "EQUIPMENT"]
    location: str


class PersonalReservation(BaseModel):
    """An owner's reservation with nullable current resource information."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    resource_id: str
    resource: ReservationResourceSummary | None
    start_time: AwareDatetime
    end_time: AwareDatetime
    checkin_deadline: AwareDatetime | None
    status: str


class PersonalReservationsResponse(BaseModel):
    """Personal reservation history, including an empty list when none exists."""

    items: list[PersonalReservation]


def reservation_json(reservation: "Reservation") -> dict[str, str]:
    """Convert a saved reservation into the frontend's existing JSON format."""
    return {
        "id": str(reservation.id),
        "userId": str(reservation.user_id),
        "resourceId": str(reservation.resource_id),
        "startTime": reservation.start_time.isoformat(),
        "endTime": reservation.end_time.isoformat(),
        "status": reservation.status,
        "createdAt": reservation.created_at.isoformat(),
    }
