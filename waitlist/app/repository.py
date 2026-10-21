"""Queue reads shared by future Waitlist endpoints."""

from datetime import datetime

from sqlalchemy import select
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
