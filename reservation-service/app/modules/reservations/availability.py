"""Read allocation availability in batches from Reservation-service storage."""

from collections.abc import Collection
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ResourceAllocation


def unavailable_resource_ids(
    db: Session,
    resource_ids: Collection[int],
    *,
    start_time: datetime,
    end_time: datetime,
) -> frozenset[int]:
    """Find blocked IDs for a validated, timezone-aware interval in one read."""
    if not resource_ids:
        return frozenset()

    statement = select(ResourceAllocation.resource_id).where(
        ResourceAllocation.resource_id.in_(resource_ids),
        ResourceAllocation.released_at.is_(None),
        ResourceAllocation.start_time < end_time.astimezone(UTC),
        ResourceAllocation.end_time > start_time.astimezone(UTC),
    ).distinct()
    return frozenset(db.scalars(statement))
