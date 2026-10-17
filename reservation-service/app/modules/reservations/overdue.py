"""Queries for reservations whose check-in deadline has passed."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Reservation


def find_overdue_checkins(db: Session, as_of: datetime) -> list[Reservation]:
    """Return confirmed reservations with stored deadlines due by ``as_of``."""
    statement = (
        select(Reservation)
        .where(
            Reservation.status == "CONFIRMED",
            Reservation.checkin_deadline.is_not(None),
            Reservation.checkin_deadline <= as_of,
        )
        .order_by(Reservation.checkin_deadline, Reservation.id)
    )
    return list(db.scalars(statement))
