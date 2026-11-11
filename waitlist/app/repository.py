"""Waitlist queue and operation reads; callers own transactions."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import WaitlistEntry, WaitlistOperation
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


def find_next_waiting_entry(
    session: Session, resource_id: int, desired_start: datetime, desired_end: datetime,
    *, excluded_entry_ids: tuple[int, ...] = (),
) -> WaitlistEntry | None:
    """Lock the first waiting candidate, waiting for earlier locked entries."""
    statement = select(WaitlistEntry).where(
        WaitlistEntry.resource_id == resource_id,
        WaitlistEntry.desired_start == desired_start,
        WaitlistEntry.desired_end == desired_end,
        WaitlistEntry.status == "WAITING",
    )
    if excluded_entry_ids:
        statement = statement.where(WaitlistEntry.id.not_in(excluded_entry_ids))
    return session.scalar(
        statement.order_by(WaitlistEntry.created_at, WaitlistEntry.id)
        .limit(1)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def read_operation(
    session: Session, operation_type: Literal["SELECT", "ACKNOWLEDGE"], operation_id: UUID,
) -> WaitlistOperation | None:
    """Read a saved result by its operation type and UUID."""
    return session.scalar(
        select(WaitlistOperation)
        .where(
            WaitlistOperation.operation_type == operation_type,
            WaitlistOperation.operation_id == operation_id,
        )
        .execution_options(populate_existing=True)
    )


def get_entry_for_update(session: Session, entry_id: int) -> WaitlistEntry | None:
    """Lock an entry and refresh its current state for the caller's checks."""
    return session.scalar(
        select(WaitlistEntry)
        .where(WaitlistEntry.id == entry_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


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
