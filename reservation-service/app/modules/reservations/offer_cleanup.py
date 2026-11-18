"""Local expiry and recorded leave cleanup, independent of remote delivery."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt
from app.modules.reservations.offer_closure import close_pending_offer

logger = logging.getLogger(__name__)
SessionFactory = Callable[[], Session]
Clock = Callable[[], datetime]


def cleanup_pending_offer(offer_id: int, session_factory: SessionFactory, clock: Clock) -> bool:
    """Refresh under the established locks; a stale scan cannot close a claim."""
    with session_factory() as db, db.begin():
        offer = db.get(Offer, offer_id)
        if offer is None:
            return False
        selection_id = offer.selection_operation_id
        operation_id = db.scalar(select(QueueSelectionAttempt.queue_processing_id).where(
            QueueSelectionAttempt.operation_id == selection_id,
        ))
        operation = db.scalar(select(QueueProcessingOperation).where(
            QueueProcessingOperation.id == operation_id,
        ).with_for_update().execution_options(populate_existing=True))
        attempt = db.scalar(select(QueueSelectionAttempt).where(
            QueueSelectionAttempt.operation_id == selection_id,
        ).with_for_update().execution_options(populate_existing=True))
        offer = db.scalar(select(Offer).where(Offer.id == offer_id).with_for_update()
                          .execution_options(populate_existing=True))
        if offer is None or offer.status != "PENDING":
            return False
        if operation is None or attempt is None:
            raise RuntimeError("Pending offer has no queue processing history")
        now = clock()
        if offer.leave_requested_at is not None:
            close_pending_offer(db, operation, attempt, offer, now,
                                status="INVALIDATED", close_reason="WAITLIST_ENTRY_NOT_ACTIVE")
        elif offer.expires_at is not None and now >= offer.expires_at:
            close_pending_offer(db, operation, attempt, offer, now,
                                status="EXPIRED", close_reason="TTL_ELAPSED")
        else:
            return False
        return True


def run_offer_cleanup_pass(
    session_factory: SessionFactory, *, clock: Clock = lambda: datetime.now(UTC),
) -> int:
    """Use two pending scans, then one independent transaction per candidate."""
    as_of = clock()
    with session_factory() as db:
        expired = db.scalars(select(Offer.id).where(
            Offer.status == "PENDING", Offer.expires_at <= as_of,
        )).all()
        left = db.scalars(select(Offer.id).where(
            Offer.status == "PENDING", Offer.leave_requested_at.is_not(None),
        )).all()
    changed = 0
    for offer_id in sorted(set(expired) | set(left)):
        try:
            changed += cleanup_pending_offer(offer_id, session_factory, clock)
        except Exception:
            # Never log database exception text, credentials or payloads.
            logger.error("Offer cleanup failed for offer %s; retrying next pass", offer_id)
    return changed
