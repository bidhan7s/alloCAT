"""Recoverable notification generation from Reservation-owned records."""

import logging
from collections.abc import Callable
from datetime import UTC

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Notification, Reservation

logger = logging.getLogger(__name__)
SessionFactory = Callable[[], Session]


def _confirm_booking(reservation_id: int, session_factory: SessionFactory) -> bool:
    with session_factory() as db, db.begin():
        reservation = db.scalar(
            select(Reservation)
            .where(Reservation.id == reservation_id, Reservation.booking_notification_pending.is_(True))
            .with_for_update(skip_locked=True)
        )
        if reservation is None:
            return False
        # Only committed bookings reach this separate transaction. No remote
        # calls or notification inserts occur inside the booking transaction.
        db.execute(insert(Notification).values(
            user_id=reservation.user_id,
            event_type="BOOKING_CONFIRMED",
            event_id=reservation.id,
            payload={
                "reservationId": str(reservation.id),
                "resourceId": str(reservation.resource_id),
                "startTime": reservation.start_time.astimezone(UTC).isoformat(),
                "endTime": reservation.end_time.astimezone(UTC).isoformat(),
            },
        ).on_conflict_do_nothing(constraint="uq_notifications_recipient_event"))
        reservation.booking_notification_pending = False
    return True


def run_booking_notification_pass(session_factory: SessionFactory, *, batch_size: int = 100) -> int:
    """Complete a bounded batch; failed records remain pending for a later poll."""
    if not 1 <= batch_size <= 100:
        raise ValueError("Notification batch size must be between 1 and 100")
    with session_factory() as db:
        ids = list(db.scalars(
            select(Reservation.id)
            .where(Reservation.booking_notification_pending.is_(True))
            .order_by(Reservation.id)
            .limit(batch_size)
        ))
    completed = 0
    for reservation_id in ids:
        try:
            completed += _confirm_booking(reservation_id, session_factory)
        except Exception:
            # Avoid logging private payloads or database exception details.
            logger.error("Booking notice failed for reservation %s; retrying next pass", reservation_id)
    return completed
