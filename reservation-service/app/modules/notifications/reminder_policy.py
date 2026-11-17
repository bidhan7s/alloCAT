"""Room reminders are useful only during the currently open check-in window."""

from datetime import datetime

from sqlalchemy import ColumnElement, or_, select

from app.models import CheckIn, Notification, Reservation, ResourceAllocation


def room_reminder_conditions(now: datetime | ColumnElement) -> tuple[ColumnElement[bool], ...]:
    """Reuse the stored room deadline; equipment has no check-in deadline."""
    return (
        Reservation.status == "CONFIRMED",
        Reservation.checkin_deadline.is_not(None),
        Reservation.start_time <= now,
        Reservation.checkin_deadline > now,
        Reservation.end_time > now,
        ~select(CheckIn.id).where(CheckIn.reservation_id == Reservation.id).exists(),
        select(ResourceAllocation.id).where(
            ResourceAllocation.reservation_id == Reservation.id,
            ResourceAllocation.released_at.is_(None),
        ).exists(),
    )


def reminder_is_visible(now: datetime | ColumnElement) -> ColumnElement[bool]:
    """Keep stored history, but hide reminders whose booking is no longer eligible."""
    return or_(
        Notification.event_type != "ROOM_CHECKIN_REMINDER",
        select(Reservation.id).where(
            Reservation.id == Notification.event_id,
            Reservation.user_id == Notification.user_id,
            *room_reminder_conditions(now),
        ).exists(),
    )
