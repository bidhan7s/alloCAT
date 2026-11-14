"""Record queue work and replacement protection inside a release transaction."""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import QueueProcessingOperation, Reservation, ResourceAllocation


def protect_released_capacity(
    db: Session, reservation: Reservation, released_at: datetime, *, reason: str,
) -> QueueProcessingOperation:
    """The caller holds the source locks and owns commit/rollback."""
    remaining = reservation.end_time - max(released_at, reservation.start_time)
    close_reason = None
    if released_at >= reservation.end_time:
        close_reason = "INTERVAL_ENDED"
    elif remaining < timedelta(minutes=15):
        close_reason = "INSUFFICIENT_TIME"

    operation = QueueProcessingOperation(
        source_reservation_id=reservation.id,
        release_reason=reason,
        resource_id=reservation.resource_id,
        queue_start=reservation.start_time,
        queue_end=reservation.end_time,
        protected_start=max(released_at, reservation.start_time) if close_reason is None else None,
        protected_end=reservation.end_time if close_reason is None else None,
        status="PROCESSING" if close_reason is None else "CLOSED",
        finished_at=released_at if close_reason is not None else None,
        close_reason=close_reason,
    )
    # Release the old GiST-protected allocation before inserting its replacement.
    db.flush()
    db.add(operation)
    db.flush()
    if close_reason is None:
        db.add(ResourceAllocation(
            resource_id=reservation.resource_id,
            start_time=operation.protected_start,
            end_time=operation.protected_end,
            queue_operation_id=operation.id,
        ))
    return operation
