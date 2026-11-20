"""Recoverable notification generation from Reservation-owned records."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Notification, Offer, Reservation
from app.modules.reservations.service import MIN_DURATION_MINUTES

logger = logging.getLogger(__name__)
SessionFactory = Callable[[], Session]
BOOKING_RETRY_DELAY = timedelta(seconds=60)


def _booking_due(now: datetime):
    return (
        Reservation.booking_notification_pending.is_(True),
        (Reservation.booking_notification_retry_at.is_(None)
         | (Reservation.booking_notification_retry_at <= now)),
    )


def _confirm_booking(
    reservation_id: int, session_factory: SessionFactory, clock: Callable[[], datetime],
) -> bool:
    with session_factory() as db, db.begin():
        reservation = db.scalar(
            select(Reservation)
            .where(Reservation.id == reservation_id, *_booking_due(clock()))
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
        reservation.booking_notification_retry_at = None
    return True


def run_booking_notification_pass(
    session_factory: SessionFactory, *, batch_size: int = 100,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    """Complete a bounded batch, temporarily excluding failed rows from selection."""
    if not 1 <= batch_size <= 100:
        raise ValueError("Notification batch size must be between 1 and 100")
    with session_factory() as db:
        ids = list(db.scalars(
            select(Reservation.id)
            .where(*_booking_due(clock()))
            .order_by(Reservation.id)
            .limit(batch_size)
        ))
    completed = 0
    for reservation_id in ids:
        try:
            completed += _confirm_booking(reservation_id, session_factory, clock)
        except Exception:
            # The failed insert has rolled back. Save backoff separately and
            # never defer a booking another worker has already completed.
            try:
                with session_factory() as db, db.begin():
                    reservation = db.scalar(select(Reservation).where(
                        Reservation.id == reservation_id, *_booking_due(clock()),
                    ).with_for_update(skip_locked=True))
                    if reservation is not None:
                        reservation.booking_notification_retry_at = clock() + BOOKING_RETRY_DELAY
            except Exception:
                logger.error("Could not defer booking notice for reservation %s", reservation_id)
            # Avoid logging private payloads or database exception details.
            logger.error("Booking notice failed for reservation %s; retry deferred", reservation_id)
    return completed


def _notify_offer(offer_id: int, session_factory: SessionFactory, clock: Callable[[], datetime]) -> bool:
    with session_factory() as db, db.begin():
        offer = db.scalar(select(Offer).where(Offer.id == offer_id).with_for_update(skip_locked=True))
        now = clock()  # Recheck time after acquiring the row lock.
        if (
            offer is None or offer.status != "PENDING" or offer.ready_at is None
            or offer.ready_at > now or offer.expires_at is None or now >= offer.expires_at
            or offer.end_time - max(now, offer.start_time) < timedelta(minutes=MIN_DURATION_MINUTES)
        ):
            return False
        notification_id = db.scalar(insert(Notification).values(
            user_id=offer.user_id, event_type="OFFER_READY", event_id=offer.id,
            payload={
                "offerId": str(offer.id), "resourceId": str(offer.resource_id),
                "startTime": offer.start_time.astimezone(UTC).isoformat(),
                "endTime": offer.end_time.astimezone(UTC).isoformat(),
                "expiresAt": offer.expires_at.astimezone(UTC).isoformat(),
            },
        ).on_conflict_do_nothing(constraint="uq_notifications_recipient_event").returning(Notification.id))
    return notification_id is not None


def run_offer_notification_pass(
    session_factory: SessionFactory, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    batch_size: int = 100,
) -> int:
    """Recover notices from committed readiness markers, independently of queue work."""
    if not 1 <= batch_size <= 100:
        raise ValueError("Notification batch size must be between 1 and 100")
    now = clock()
    with session_factory() as db:
        ids = list(db.scalars(select(Offer.id).where(
            Offer.status == "PENDING", Offer.ready_at.is_not(None), Offer.ready_at <= now,
            Offer.expires_at > now,
            Offer.end_time >= func.greatest(Offer.start_time, now) + timedelta(minutes=MIN_DURATION_MINUTES),
            ~select(Notification.id).where(
                Notification.user_id == Offer.user_id,
                Notification.event_type == "OFFER_READY", Notification.event_id == Offer.id,
            ).exists(),
        ).order_by(Offer.ready_at, Offer.id).limit(batch_size)))
    created = 0
    for offer_id in ids:
        try:
            created += _notify_offer(offer_id, session_factory, clock)
        except Exception:
            logger.error("Offer notice failed for offer %s; retrying next pass", offer_id)
    return created
