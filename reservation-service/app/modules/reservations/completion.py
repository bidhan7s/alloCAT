"""Complete ended bookings without changing check-in or terminal history."""

from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import CheckIn, Reservation, ResourceAllocation


def find_due_completions(db: Session, as_of: datetime) -> list[int]:
    # Booking and claim writers persist a deadline for rooms, and none for
    # equipment. Room completion requires the durable successful check-in.
    checked_in = select(CheckIn.id).where(CheckIn.reservation_id == Reservation.id).exists()
    return list(db.scalars(select(Reservation.id).where(
        Reservation.end_time <= as_of,
        or_(
            and_(Reservation.status == "ACTIVE", checked_in),
            and_(Reservation.status == "CONFIRMED", Reservation.checkin_deadline.is_(None)),
        ),
    ).order_by(Reservation.end_time, Reservation.id)))


def complete_reservation(db: Session, reservation_id: int, as_of: datetime) -> bool:
    """Commit completion and release together, rechecking after acquiring locks."""
    try:
        reservation = db.scalar(select(Reservation).where(
            Reservation.id == reservation_id,
        ).with_for_update().execution_options(populate_existing=True))
        if reservation is None or reservation.end_time > as_of:
            db.rollback()
            return False
        checked_in = db.scalar(select(CheckIn.id).where(
            CheckIn.reservation_id == reservation.id,
        )) is not None
        if not (
            (reservation.status == "ACTIVE" and checked_in)
            or (reservation.status == "CONFIRMED" and reservation.checkin_deadline is None)
        ):
            db.rollback()
            return False
        allocation = db.scalar(select(ResourceAllocation).where(
            ResourceAllocation.reservation_id == reservation.id,
        ).with_for_update().execution_options(populate_existing=True))
        if allocation is None or allocation.released_at is not None:
            raise RuntimeError("Completing reservation has no unreleased allocation.")
        reservation.status = "COMPLETED"
        reservation.completed_at = as_of
        reservation.released_at = as_of
        allocation.released_at = as_of
        # The interval has ended: there is no useful remainder to offer.
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
