"""Queue reads shared by future Waitlist endpoints."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import WaitlistEntry
from app.models.waitlist_entry import ACTIVE_WAITLIST_STATUSES


def list_queue_entries(
    session: Session, resource_id: int, desired_start: datetime, desired_end: datetime
) -> list[WaitlistEntry]:
    """Return active entries for one exact resource/time queue in FIFO order."""
    statement = (
        select(WaitlistEntry)
        .where(
            WaitlistEntry.resource_id == resource_id,
            WaitlistEntry.desired_start == desired_start,
            WaitlistEntry.desired_end == desired_end,
            WaitlistEntry.status.in_(ACTIVE_WAITLIST_STATUSES),
        )
        .order_by(WaitlistEntry.created_at, WaitlistEntry.id)
    )
    return list(session.scalars(statement))


def personal_entries_with_positions(session: Session, user_id: int):
    """Rank every active queue before filtering to the authenticated owner."""
    positions = select(
        WaitlistEntry.id,
        func.row_number().over(
            partition_by=(
                WaitlistEntry.resource_id, WaitlistEntry.desired_start, WaitlistEntry.desired_end,
            ),
            order_by=(WaitlistEntry.created_at, WaitlistEntry.id),
        ).label("position"),
    ).where(WaitlistEntry.status.in_(ACTIVE_WAITLIST_STATUSES)).subquery()
    return session.execute(
        select(WaitlistEntry, positions.c.position)
        .join(positions, positions.c.id == WaitlistEntry.id)
        .where(WaitlistEntry.user_id == user_id)
        .order_by(WaitlistEntry.created_at, WaitlistEntry.id)
    ).all()
