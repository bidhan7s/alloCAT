"""Close owned pending offers while retaining protected, blocked queue work."""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt
from app.modules.reservations.errors import reservation_error
from app.modules.reservations.offer_closure import close_pending_offer


def _decline_once(
    db: Session, user_id: int, offer_id: int, clock: Callable[[], datetime],
) -> dict[str, str]:
    offer = db.scalar(select(Offer).where(Offer.id == offer_id, Offer.user_id == user_id))
    if offer is None:
        raise reservation_error(404, "OFFER_NOT_FOUND", "That offer could not be found.")
    operation_id = db.scalar(select(QueueSelectionAttempt.queue_processing_id).where(
        QueueSelectionAttempt.operation_id == offer.selection_operation_id,
    ))
    operation = db.scalar(select(QueueProcessingOperation).where(
        QueueProcessingOperation.id == operation_id,
    ).with_for_update().execution_options(populate_existing=True))
    attempt = db.scalar(select(QueueSelectionAttempt).where(
        QueueSelectionAttempt.operation_id == offer.selection_operation_id,
    ).with_for_update().execution_options(populate_existing=True))
    offer = db.scalar(select(Offer).where(
        Offer.id == offer_id, Offer.user_id == user_id,
    ).with_for_update().execution_options(populate_existing=True))
    if offer is None or operation is None or attempt is None:
        raise RuntimeError("Offer has no matching queue processing history")
    if offer.status == "DECLINED":
        if offer.closed_at is None:
            raise RuntimeError("Declined offer has no closure timestamp")
        return {
            "id": str(offer.id), "status": "DECLINED",
            "closedAt": offer.closed_at.astimezone(UTC).isoformat(),
        }
    if offer.status != "PENDING":
        raise reservation_error(409, "OFFER_NOT_DECLINABLE", "This offer cannot be declined.")
    if offer.leave_requested_at is not None:
        raise reservation_error(409, "WAITLIST_ENTRY_NOT_ACTIVE", "You have already left this queue.")
    now = clock()
    if offer.expires_at is None or now >= offer.expires_at:
        raise reservation_error(409, "OFFER_EXPIRED", "This offer has expired.")
    close_pending_offer(
        db, operation, attempt, offer, now,
        status="DECLINED", close_reason="RECIPIENT_DECLINED",
    )
    return {"id": str(offer.id), "status": "DECLINED", "closedAt": now.astimezone(UTC).isoformat()}


def decline_offer(
    db: Session, user_id: int, offer_id: int, *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, str]:
    """Commit local decline only; delivery and candidate creation are separate."""
    try:
        result = _decline_once(db, user_id, offer_id, clock)
        db.commit()
        return result
    except (DisconnectionError, InterfaceError, OperationalError, TimeoutError) as exc:
        db.rollback()
        error = reservation_error(503, "DECLINE_STORAGE_UNAVAILABLE", "Your decline could not be completed. Please retry.")
        error.detail["retryable"] = True
        error.headers = {"Retry-After": "5"}
        raise error from exc
    except Exception:
        db.rollback()
        raise
