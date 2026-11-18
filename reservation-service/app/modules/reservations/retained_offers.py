"""Retained pending offer preflight against the provisional Waitlist state read."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.internal_clients import _request, internal_dependency_unavailable
from app.models import Offer, QueueProcessingOperation, QueueSelectionAttempt
from app.modules.reservations.offer_cleanup import cleanup_pending_offer
from app.modules.reservations.offer_closure import close_pending_offer
from app.modules.reservations.offer_leave import record_offer_leave

SessionFactory = Callable[[], Session]
Clock = Callable[[], datetime]
Result = Literal["unchanged", "marked", "repaired", "changed", "unresolved"]


@dataclass(frozen=True)
class RetainedOffer:
    offer_id: int
    entry_id: int
    user_id: int
    selection_id: UUID
    queue_processing_id: int


@dataclass
class PreflightResult:
    checked: int = 0
    unchanged: int = 0
    repaired: int = 0
    changed: int = 0
    unresolved: int = 0


def _apply(
    work: RetainedOffer, remote_state: str, session_factory: SessionFactory, clock: Clock,
) -> Result:
    with session_factory() as db:
        operation = db.scalar(select(QueueProcessingOperation).where(
            QueueProcessingOperation.id == work.queue_processing_id,
        ).with_for_update().execution_options(populate_existing=True))
        attempt = db.scalar(select(QueueSelectionAttempt).where(
            QueueSelectionAttempt.operation_id == work.selection_id,
        ).with_for_update().execution_options(populate_existing=True))
        offer = db.scalar(select(Offer).where(Offer.id == work.offer_id)
                          .with_for_update().execution_options(populate_existing=True))
        if (operation is None or attempt is None or offer is None
                or offer.selection_operation_id != work.selection_id
                or offer.waitlist_entry_id != work.entry_id or offer.user_id != work.user_id
                or attempt.queue_processing_id != work.queue_processing_id
                or attempt.selected_entry_id != work.entry_id or attempt.selected_user_id != work.user_id
                or operation.resource_id != offer.resource_id
                or operation.queue_start != offer.queue_start or operation.queue_end != offer.queue_end):
            return "unresolved"
        if remote_state == "CLAIMED" or offer.status == "CLAIMED":
            return "changed" if remote_state == offer.status == "CLAIMED" else "unresolved"
        if offer.status != "PENDING":
            return "changed"
        if offer.ready_at is None or offer.acknowledged_at is None:
            return "unresolved"
        if remote_state == "CANCELLED":
            decision = record_offer_leave(db, work.offer_id, work.selection_id,
                                          work.entry_id, work.user_id, clock=clock)
            return "marked" if decision["outcome"] == "LEAVE_RECORDED" else "unresolved"
        if offer.leave_requested_at is not None:
            # A prior committed local leave remains authoritative even if its
            # remote cancellation was interrupted. Reuse the normal cleanup path.
            return "marked"
        if remote_state == "OFFER_EXPIRED":
            close_pending_offer(db, operation, attempt, offer, clock(),
                                status="INVALIDATED", close_reason="WAITLIST_ENTRY_NOT_ACTIVE")
            db.commit()
            return "repaired"
        return "unchanged"


def reconcile_retained_offers(
    session_factory: SessionFactory, client: httpx.Client, settings: Settings,
    *, clock: Clock = lambda: datetime.now(UTC),
) -> PreflightResult:
    """Repair a snapshot only; never enable claims, deliver or advance the queue."""
    if settings.reservation_claims_enabled:
        raise ValueError("Retained offer preflight requires RESERVATION_CLAIMS_ENABLED=false")
    with session_factory() as db:
        rows = db.execute(select(Offer, QueueSelectionAttempt.queue_processing_id).join(
            QueueSelectionAttempt, QueueSelectionAttempt.operation_id == Offer.selection_operation_id,
        ).where(Offer.status == "PENDING").order_by(Offer.id)).all()
        pending = [RetainedOffer(offer.id, offer.waitlist_entry_id, offer.user_id,
                                offer.selection_operation_id, operation_id)
                   for offer, operation_id in rows]
    result = PreflightResult()
    for work in pending:
        result.checked += 1
        body = {"operationId": str(work.selection_id), "entryId": str(work.entry_id),
                "offerId": str(work.offer_id)}
        try:
            payload = _request(client, settings, "waitlist", "POST", "waitlists/offer-state", body=body)
            if not isinstance(payload, dict) or not any(payload == {**body, "status": state} for state in (
                "OFFERED", "CLAIMED", "CANCELLED", "OFFER_EXPIRED",
            )):
                raise internal_dependency_unavailable()
            outcome = _apply(work, payload["status"], session_factory, clock)
            if outcome == "marked":
                cleanup_pending_offer(work.offer_id, session_factory, clock)
                outcome = "repaired"
            if outcome == "unchanged":
                result.unchanged += 1
            elif outcome == "repaired":
                result.repaired += 1
            elif outcome == "changed":
                result.changed += 1
            else:
                result.unresolved += 1
        except (HTTPException, SQLAlchemyError, RuntimeError):
            result.unresolved += 1
    return result
