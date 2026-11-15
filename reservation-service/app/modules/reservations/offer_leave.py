"""Serialize offered queue leaves with local claims, retaining the pending hold."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt
from app.modules.reservations.errors import reservation_error


def record_offer_leave(
    db: Session, offer_id: int, operation_id: UUID, entry_id: int, user_id: int,
    *, clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, str]:
    try:
        operation = db.scalar(select(QueueProcessingOperation).join(
            QueueSelectionAttempt,
            QueueSelectionAttempt.queue_processing_id == QueueProcessingOperation.id,
        ).where(QueueSelectionAttempt.operation_id == operation_id).with_for_update(
            of=QueueProcessingOperation,
        ).execution_options(populate_existing=True))
        offer = db.scalar(select(Offer).where(
            Offer.id == offer_id, Offer.selection_operation_id == operation_id,
            Offer.waitlist_entry_id == entry_id, Offer.user_id == user_id,
        ).with_for_update().execution_options(populate_existing=True))
        if operation is None or offer is None or offer.status == "AWAITING_ACK":
            raise reservation_error(409, "OPERATION_CONFLICT", "The offer binding does not match.")
        if offer.status == "CLAIMED":
            outcome = "CLAIMED"
        elif offer.status == "PENDING":
            if offer.leave_requested_at is None:
                offer.leave_requested_at = clock()
            outcome = "LEAVE_RECORDED"
        else:
            outcome = "CLOSED"
        result = {"operationId": str(operation_id), "entryId": str(entry_id),
                  "offerId": str(offer_id), "outcome": outcome}
        db.commit()
        return result
    except (DisconnectionError, InterfaceError, OperationalError, TimeoutError) as exc:
        db.rollback()
        error = reservation_error(503, "OFFER_LEAVE_UNAVAILABLE", "The leave decision is unavailable. Please retry.")
        error.detail["retryable"] = True
        error.headers = {"Retry-After": "5"}
        raise error from exc
    except Exception:
        db.rollback()
        raise
