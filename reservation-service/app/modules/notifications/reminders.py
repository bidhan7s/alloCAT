"""Recover room reminders without creating a second worker or queue."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Notification, Reservation
from app.modules.notifications.reminder_policy import room_reminder_conditions

logger = logging.getLogger(__name__)
SessionFactory = Callable[[], Session]
Clock = Callable[[], datetime]


def _remind(reservation_id: int, session_factory: SessionFactory, clock: Clock) -> bool:
    with session_factory() as db, db.begin():
        # Check-in and no-show processing acquire this same reservation lock.
        row = db.scalar(select(Reservation).where(
            Reservation.id == reservation_id,
        ).with_for_update(skip_locked=True))
        if row is None or db.scalar(select(Reservation.id).where(
            Reservation.id == reservation_id, *room_reminder_conditions(clock()),
        )) is None:
            return False
        notification_id = db.scalar(insert(Notification).values(
            user_id=row.user_id, event_type="ROOM_CHECKIN_REMINDER", event_id=row.id,
            payload={
                "reservationId": str(row.id), "resourceId": str(row.resource_id),
                "startTime": row.start_time.astimezone(UTC).isoformat(),
                "checkinDeadline": row.checkin_deadline.astimezone(UTC).isoformat(),
            },
        ).on_conflict_do_nothing(constraint="uq_notifications_recipient_event").returning(Notification.id))
    return notification_id is not None


def run_room_reminder_pass(
    session_factory: SessionFactory, *, clock: Clock = lambda: datetime.now(UTC), batch_size: int = 100,
) -> int:
    """Scan a bounded batch; durable reservations and uniqueness make retries safe."""
    if not 1 <= batch_size <= 100:
        raise ValueError("Notification batch size must be between 1 and 100")
    with session_factory() as db:
        ids = list(db.scalars(select(Reservation.id).where(
            *room_reminder_conditions(clock()),
            ~select(Notification.id).where(
                Notification.user_id == Reservation.user_id,
                Notification.event_type == "ROOM_CHECKIN_REMINDER",
                Notification.event_id == Reservation.id,
            ).exists(),
        ).order_by(Reservation.checkin_deadline, Reservation.id).limit(batch_size)))
    created = 0
    for reservation_id in ids:
        try:
            created += _remind(reservation_id, session_factory, clock)
        except Exception:
            logger.error("Room reminder failed for reservation %s; retrying next pass", reservation_id)
    return created
