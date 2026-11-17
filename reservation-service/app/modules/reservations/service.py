"""Booking rules and atomic storage, independent of backend-owned tables."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import CheckIn, Reservation, ResourceAllocation
from app.modules.reservations.account_limit import enforce_account_reservation_limit
from app.modules.reservations.errors import reservation_error
from app.modules.reservations.qr import parse_room_qr_payload
from app.modules.reservations.queue_release import protect_released_capacity
from app.modules.reservations.schemas import (
    PersonalReservation,
    PersonalReservationsResponse,
    ReservationCreateBody,
    ReservationResourceSummary,
    reservation_json,
)
from app.resources import resource_service_unavailable

MIN_DURATION_MINUTES = 15
CHECKIN_GRACE_MINUTES = 15


def list_personal_reservations(db: Session, user_id: int) -> list[Reservation]:
    """Return all history for the trusted current user, newest start first."""
    statement = (
        select(Reservation)
        .where(Reservation.user_id == user_id)
        .order_by(Reservation.start_time.desc(), Reservation.id.desc())
    )
    return list(db.scalars(statement).all())


def get_personal_reservations(
    db: Session,
    user_id: int,
    *,
    get_resource: Callable[[int], ReservationResourceSummary | None],
) -> PersonalReservationsResponse:
    """Enrich owner history using resource summaries supplied by the API adapter.

    The lookup returns None only for a confirmed missing resource and raises a
    retryable service error when the resource API is unavailable.
    """
    reservations = list_personal_reservations(db, user_id)
    resources: dict[int, ReservationResourceSummary | None] = {}
    items: list[PersonalReservation] = []

    for reservation in reservations:
        resource_id = reservation.resource_id
        if resource_id not in resources:
            resource = get_resource(resource_id)
            if resource is not None and resource.id != str(resource_id):
                raise reservation_error(
                    503,
                    "RESOURCE_SERVICE_UNAVAILABLE",
                    "Resource information is unavailable. Please try again.",
                )
            resources[resource_id] = resource

        items.append(PersonalReservation(
            id=str(reservation.id),
            resource_id=str(resource_id),
            resource=resources[resource_id],
            start_time=reservation.start_time.astimezone(UTC),
            end_time=reservation.end_time.astimezone(UTC),
            checkin_deadline=reservation.checkin_deadline,
            status=reservation.status,
        ))

    return PersonalReservationsResponse(items=items)


def cancel_reservation(
    db: Session, user_id: int, reservation_id: int
) -> dict[str, str]:
    """Cancel an owner's future confirmed booking and release its claim atomically."""
    try:
        reservation = db.scalar(
            select(Reservation)
            .where(
                Reservation.id == reservation_id,
                Reservation.user_id == user_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if reservation is None:
            raise reservation_error(
                404, "RESERVATION_NOT_FOUND", "That reservation could not be found."
            )
        if reservation.status != "CONFIRMED":
            raise reservation_error(
                409,
                "RESERVATION_NOT_CANCELLABLE",
                "Only confirmed reservations can be cancelled.",
            )

        allocation = db.scalar(
            select(ResourceAllocation)
            .where(ResourceAllocation.reservation_id == reservation.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if allocation is None or allocation.released_at is not None:
            raise reservation_error(
                500, "INTERNAL_ERROR", "Something went wrong. Please try again."
            )

        now = datetime.now(UTC)
        if now >= reservation.start_time:
            raise reservation_error(
                409,
                "RESERVATION_ALREADY_STARTED",
                "Reservations can only be cancelled before their start time.",
            )

        reservation.status = "CANCELLED"
        reservation.cancelled_at = now
        reservation.released_at = now
        allocation.released_at = now
        protect_released_capacity(db, reservation, now, reason="CANCELLATION")
        result = {
            "id": str(reservation.id),
            "status": "CANCELLED",
            "cancelledAt": now.isoformat(),
            "releasedAt": now.isoformat(),
        }
        db.commit()
    except Exception:
        db.rollback()
        raise

    return result


@dataclass(frozen=True)
class BookingResource:
    """The resource information needed for booking, supplied by the API adapter."""

    id: int
    status: str
    kind: Literal["ROOM", "EQUIPMENT"]


def check_in_reservation(
    db: Session,
    user_id: int,
    reservation_id: int,
    qr_payload: str,
    *,
    get_resource: Callable[[int], BookingResource | None],
) -> dict[str, str]:
    """Record first room check-in or acknowledge an owner's stored success.

    The caller supplies verified identity and a lazy resource lookup. Serialize
    with no-show processing on the reservation before locking its allocation.
    """
    try:
        reservation = db.scalar(
            select(Reservation)
            .where(
                Reservation.id == reservation_id,
                Reservation.user_id == user_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if reservation is None:
            raise reservation_error(
                404, "RESERVATION_NOT_FOUND", "That reservation could not be found."
            )

        try:
            room_id = parse_room_qr_payload(qr_payload)
        except (TypeError, ValueError) as exc:
            raise reservation_error(
                422, "INVALID_ROOM_QR", "Scan a valid room QR code."
            ) from exc
        if room_id != reservation.resource_id:
            raise reservation_error(
                409, "ROOM_QR_MISMATCH", "This QR code identifies a different room."
            )

        check_in = db.scalar(
            select(CheckIn)
            .where(CheckIn.reservation_id == reservation.id)
            .execution_options(populate_existing=True)
        )
        if check_in is not None:
            if reservation.status not in ("ACTIVE", "COMPLETED", "EXPIRED"):
                raise reservation_error(
                    500, "INTERNAL_ERROR", "Something went wrong. Please try again."
                )
            checked_in_at = check_in.checked_in_at
        else:
            if reservation.status != "CONFIRMED":
                raise reservation_error(
                    409, "RESERVATION_NOT_CHECKIN_ELIGIBLE",
                    "This reservation is not eligible for check-in.",
                )
            resource = get_resource(reservation.resource_id)
            if resource is None:
                raise reservation_error(
                    404, "RESOURCE_NOT_FOUND", "That resource does not exist."
                )
            if (
                resource.id != reservation.resource_id
                or resource.kind not in ("ROOM", "EQUIPMENT")
                or resource.status not in ("ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED")
            ):
                raise resource_service_unavailable()
            if resource.kind != "ROOM":
                raise reservation_error(
                    409, "RESOURCE_NOT_ROOM",
                    "Only room reservations support QR check-in.",
                )
            if reservation.checkin_deadline is None:
                raise reservation_error(
                    500, "INTERNAL_ERROR", "Something went wrong. Please try again."
                )

            allocation = db.scalar(
                select(ResourceAllocation)
                .where(ResourceAllocation.reservation_id == reservation.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if allocation is None or allocation.released_at is not None:
                raise reservation_error(
                    500, "INTERNAL_ERROR", "Something went wrong. Please try again."
                )

            if resource.status == "DISABLED":
                raise reservation_error(
                    409, "ROOM_DISABLED",
                    "This room is disabled and cannot be checked in to.",
                )
            if resource.status != "ACTIVE":
                raise reservation_error(
                    409, "ROOM_UNAVAILABLE", "This room is not available for check-in."
                )

            checked_in_at = datetime.now(UTC)
            if checked_in_at < reservation.start_time:
                raise reservation_error(
                    409, "CHECKIN_NOT_STARTED", "The check-in window has not started."
                )
            if checked_in_at >= reservation.checkin_deadline:
                raise reservation_error(
                    409, "CHECKIN_WINDOW_CLOSED", "The check-in window has closed."
                )

            db.add(CheckIn(
                reservation_id=reservation.id,
                checked_in_at=checked_in_at,
                method="QR",
            ))
            reservation.status = "ACTIVE"

        result = {
            "id": str(reservation.id),
            "status": reservation.status,
            "checkedInAt": checked_in_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        }
        db.commit()
    except Exception:
        db.rollback()
        raise

    return result


def create_reservation(
    db: Session,
    user_id: int,
    data: ReservationCreateBody,
    *,
    get_resource: Callable[[int], BookingResource | None],
    settings: Settings,
) -> dict[str, str]:
    """Validate a booking and save its reservation and allocation together.

    The caller supplies an authenticated user ID and the resource API lookup.
    PostgreSQL remains the final authority when simultaneous bookings overlap.
    """
    resource = get_resource(data.resource_id)
    if resource is None:
        raise reservation_error(404, "RESOURCE_NOT_FOUND", "That resource does not exist.")
    if resource.id != data.resource_id or resource.kind not in ("ROOM", "EQUIPMENT"):
        raise reservation_error(
            503, "RESOURCE_SERVICE_UNAVAILABLE",
            "Resource information is unavailable. Please try again.",
        )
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
            422, "DURATION_OUT_OF_RANGE",
            f"Bookings run {MIN_DURATION_MINUTES} to "
            f"{settings.reservation_max_duration_minutes} minutes.",
        )
    if start > now + timedelta(days=settings.reservation_advance_days):
        raise reservation_error(
            422, "OUTSIDE_BOOKING_WINDOW",
            f"Bookings may start at most {settings.reservation_advance_days} days ahead.",
        )

    for attempt in range(2):
        try:
            blocking = _blocking_booking(db, data.resource_id, start, end)
            if blocking is not None:
                raise _conflict_error(blocking)

            enforce_account_reservation_limit(db, user_id)
            reservation = Reservation(
                user_id=user_id, resource_id=data.resource_id, start_time=start, end_time=end,
                booking_notification_pending=True,
                checkin_deadline=(
                    start + timedelta(minutes=CHECKIN_GRACE_MINUTES)
                    if resource.kind == "ROOM" else None
                ),
            )
            reservation.allocation = ResourceAllocation(
                resource_id=data.resource_id, start_time=start, end_time=end
            )
            db.add(reservation)
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint == "ex_resource_allocations_no_overlap":
                # Another booking may have claimed the interval after our pre-check.
                raise _conflict_error(_blocking_booking(db, data.resource_id, start, end)) from exc
            raise
        except OperationalError as exc:
            db.rollback()
            # Concurrent GiST exclusion checks can deadlock instead of reporting
            # an overlap. Retry the rolled-back transaction once, using new rows
            # and a fresh overlap check; unrelated database failures still escape.
            if attempt == 0 and getattr(exc.orig, "sqlstate", None) == "40P01":
                continue
            raise
        except Exception:
            db.rollback()
            raise
        break
    db.refresh(reservation)
    return reservation_json(reservation)


def _blocking_booking(
    db: Session, resource_id: int, start: datetime, end: datetime
) -> dict[str, str] | None:
    """Find an overlapping claim so the frontend can display conflicting times."""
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
    """Keep the existing 409 response, including the conflicting interval if known."""
    return reservation_error(
        409, "RESERVATION_CONFLICT", "That time slot is already booked.", blocking or {}
    )
