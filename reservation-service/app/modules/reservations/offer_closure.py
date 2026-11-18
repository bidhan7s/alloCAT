"""Shared local closure of a locked pending offer and its protected capacity."""

from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt, ResourceAllocation


def close_pending_offer(
    db: Session, operation: QueueProcessingOperation, attempt: QueueSelectionAttempt,
    offer: Offer, now: datetime, *,
    status: Literal["DECLINED", "EXPIRED", "INVALIDATED"], close_reason: str,
) -> None:
    """Caller holds operation, attempt and offer locks and owns the transaction."""
    if offer.status != "PENDING":
        raise RuntimeError("Only a locked pending offer can be closed")
    hold = db.scalar(select(ResourceAllocation).where(
        ResourceAllocation.offer_id == offer.id, ResourceAllocation.released_at.is_(None),
    ).with_for_update().execution_options(populate_existing=True))
    if (hold is None or hold.resource_id != offer.resource_id
            or hold.start_time != offer.start_time or hold.end_time != offer.end_time
            or operation.status != "COMPLETED" or attempt.status != "ACKNOWLEDGED"):
        raise RuntimeError("Pending offer has no matching protected workflow")
    offer.status, offer.closed_at, offer.close_reason = status, now, close_reason
    hold.released_at = now
    attempt.reconciliation_status = "REQUIRED"
    reason = None
    if now >= operation.queue_end:
        reason = "INTERVAL_ENDED"
    elif operation.queue_end - max(now, operation.queue_start) < timedelta(minutes=15):
        reason = "INSUFFICIENT_TIME"
    if reason is not None:
        operation.status, operation.finished_at, operation.close_reason = "CLOSED", now, reason
    else:
        operation.status, operation.finished_at, operation.close_reason = "PROCESSING", None, None
        # Release before inserting replacement protection: overlap checks are immediate.
        db.flush()
        db.add(ResourceAllocation(
            resource_id=operation.resource_id, start_time=operation.protected_start,
            end_time=operation.protected_end, queue_operation_id=operation.id,
        ))
    db.flush()
