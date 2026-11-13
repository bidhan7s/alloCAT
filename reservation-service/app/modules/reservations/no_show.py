"""Atomic no-show transitions for overdue reservations."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CheckIn, Reservation, ResourceAllocation
from app.modules.reservations.queue_release import protect_released_capacity


def mark_no_show(db: Session, reservation_id: int, as_of: datetime) -> bool:
    """Mark an eligible reservation as no-show and release its allocation.

    Return ``False`` when the reservation is no longer eligible after acquiring
    its row lock. The transition and allocation release commit together.
    """
    try:
        reservation = db.scalar(
            select(Reservation)
            .where(Reservation.id == reservation_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            reservation is None
            or reservation.status != "CONFIRMED"
            or reservation.checkin_deadline is None
            or reservation.checkin_deadline > as_of
            or db.scalar(
                select(CheckIn.id).where(
                    CheckIn.reservation_id == reservation.id
                )
            )
            is not None
        ):
            db.rollback()
            return False

        allocation = db.scalar(
            select(ResourceAllocation)
            .where(ResourceAllocation.reservation_id == reservation.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if allocation is None or allocation.released_at is not None:
            raise RuntimeError(
                "Confirmed reservation has no unreleased allocation."
            )

        reservation.status = "NO_SHOW"
        reservation.no_show_at = as_of
        reservation.released_at = as_of
        allocation.released_at = as_of
        protect_released_capacity(db, reservation, as_of, reason="NO_SHOW")
        db.commit()
    except Exception:
        db.rollback()
        raise

    return True
