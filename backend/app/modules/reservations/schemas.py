"""Public shapes for the booking API; camelCase keys per the auth contract."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt
from pydantic.alias_generators import to_camel

from app.models import Reservation

# PostgreSQL bigint upper bound, so oversized ids fail as 422 here, not 500 at insert.
MAX_RESOURCE_ID = 9223372036854775807


def _iso_string(value: object) -> object:
    """Timestamps arrive as ISO 8601 strings; numbers and numeric strings are not
    timestamps. Parse here instead of relying on Pydantic's datetime coercion,
    which would accept Unix timestamps."""
    if isinstance(value, datetime):
        return value  # internal/test construction
    if not isinstance(value, str):
        raise ValueError("must be an ISO 8601 timestamp string")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        # naive strings parse fine here; the service rejects missing offsets
        raise ValueError("must be an ISO 8601 timestamp string") from None


IsoDateTime = Annotated[datetime, BeforeValidator(_iso_string)]


class ReservationCreateBody(BaseModel):
    """JSON request shape; rule checks live in service.py per the spec order."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    # StrictInt: no bool/float/string coercion (`true` no longer matches resource 1).
    resource_id: StrictInt = Field(alias="resourceId", gt=0, le=MAX_RESOURCE_ID)
    start_time: IsoDateTime = Field(alias="startTime")
    end_time: IsoDateTime = Field(alias="endTime")


class ReservationCreated(BaseModel):
    """201 body, serialized camelCase with decimal string ids (auth contract)."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    user_id: str
    resource_id: str
    start_time: datetime
    end_time: datetime
    status: str
    created_at: datetime


def reservation_json(reservation: Reservation) -> dict[str, str]:
    return {
        "id": str(reservation.id),
        "userId": str(reservation.user_id),
        "resourceId": str(reservation.resource_id),
        "startTime": reservation.start_time.isoformat(),
        "endTime": reservation.end_time.isoformat(),
        "status": reservation.status,
        "createdAt": reservation.created_at.isoformat(),
    }
