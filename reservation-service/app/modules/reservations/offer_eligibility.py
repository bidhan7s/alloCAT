"""Offer-time policy snapshot; reservation creation still uses SCRUM-99's guard."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Reservation
from app.modules.reservations.account_limit import (
    COUNTED_RESERVATION_STATUSES,
    MAXIMUM_ACCOUNT_RESERVATIONS,
)


def has_offer_capacity(db: Session, user_id: int, now: datetime) -> bool:
    """Read committed capacity without reserving an account place or taking its lock."""
    count = db.scalar(select(func.count()).select_from(Reservation).where(
        Reservation.user_id == user_id,
        Reservation.status.in_(COUNTED_RESERVATION_STATUSES),
        Reservation.end_time > now,
    ))
    return count < MAXIMUM_ACCOUNT_RESERVATIONS
