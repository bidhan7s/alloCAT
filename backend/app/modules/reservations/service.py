"""Booking creation rules, checked in the order given by specs/reservation-rules.md."""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Resource, ResourceAllocation, Reservation
from app.modules.reservations.errors import reservation_error
from app.modules.reservations.schemas import ReservationCreateBody, reservation_json

MIN_DURATION_MINUTES = 15


def create_reservation(db: Session, user_id: int, data: ReservationCreateBody) -> dict[str, str]:
    """Create a CONFIRMED reservation plus its allocation in one transaction.

    The exclusion constraint ex_resource_allocations_no_overlap remains the final
    authority; the lookup before insert only gives the friendly 409 details.
    """
    resource = db.get(Resource, data.resource_id)
    if resource is None:
        raise reservation_error(404, "RESOURCE_NOT_FOUND", "That resource does not exist.")
    if resource.status != "ACTIVE":
        raise reservation_error(
            409, "RESOURCE_UNAVAILABLE", "This resource is not available for booking."
        )

    start, end = data.start_time, data.end_time
    for moment in (start, end):
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise reservation_error(
                422, "INVALID_TIME_RANGE", "Times must include a UTC offset."
            )
    now = datetime.now(UTC)
    if end <= start or start < now:
        raise reservation_error(
            422, "INVALID_TIME_RANGE", "Start must be before end and not in the past."
        )
    duration = end - start
    if (
        duration < timedelta(minutes=MIN_DURATION_MINUTES)
        or duration > timedelta(minutes=settings.reservation_max_duration_minutes)
    ):
        raise reservation_error(
            422,
            "DURATION_OUT_OF_RANGE",
            f"Bookings run {MIN_DURATION_MINUTES} to "
            f"{settings.reservation_max_duration_minutes} minutes.",
        )
    if start > now + timedelta(days=settings.reservation_advance_days):
        raise reservation_error(
            422,
            "OUTSIDE_BOOKING_WINDOW",
            f"Bookings may start at most {settings.reservation_advance_days} days ahead.",
        )

    blocking = _blocking_booking(db, data.resource_id, start, end)
    if blocking is not None:
        raise _conflict_error(blocking)

    reservation = Reservation(
        user_id=user_id, resource_id=data.resource_id, start_time=start, end_time=end
    )
    reservation.allocation = ResourceAllocation(
        resource_id=data.resource_id, start_time=start, end_time=end
    )
    db.add(reservation)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "ex_resource_allocations_no_overlap":
            # Lost the race; the winner may already be released, so refetch.
            raise _conflict_error(_blocking_booking(db, data.resource_id, start, end)) from exc
        raise
    db.refresh(reservation)
    return reservation_json(reservation)


def _blocking_booking(
    db: Session, resource_id: int, start: datetime, end: datetime
) -> dict[str, str] | None:
    row = db.execute(
        text(
            "SELECT start_time, end_time FROM resource_allocations "
            "WHERE resource_id = :rid AND released_at IS NULL "
            "AND tstzrange(start_time, end_time, '[)') && tstzrange(:s, :e, '[)') "
            "ORDER BY start_time LIMIT 1"
        ),
        {"rid": resource_id, "s": start, "e": end},
    ).first()
    if row is None:
        return None
    return {"conflictingStart": row.start_time.isoformat(), "conflictingEnd": row.end_time.isoformat()}


def _conflict_error(blocking: dict[str, str] | None) -> HTTPException:
    return reservation_error(
        409, "RESERVATION_CONFLICT", "That time slot is already booked.", blocking or {}
    )
