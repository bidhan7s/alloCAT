"""Deliver ready offers' terminal outcomes using the provisional SCRUM-89 contract."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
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

logger = logging.getLogger(__name__)
Outcome = Literal["DECLINED", "EXPIRED", "LEFT", "INVALIDATED"]


@dataclass(frozen=True)
class TerminalDelivery:
    offer_id: int
    entry_id: int
    operation_id: UUID
    queue_processing_id: int
    status: str
    close_reason: str
    closed_at: datetime
    leave_requested_at: datetime | None
    outcome: Outcome


def _delivery(offer: Offer, attempt: QueueSelectionAttempt) -> TerminalDelivery | None:
    if (attempt.reconciliation_status != "REQUIRED" or offer.ready_at is None
            or offer.acknowledged_at is None or offer.closed_at is None
            or offer.close_reason is None or offer.selection_operation_id != attempt.operation_id
            or offer.waitlist_entry_id != attempt.selected_entry_id
            or offer.user_id != attempt.selected_user_id):
        return None
    outcome: Outcome
    if offer.status == "DECLINED" and offer.close_reason == "RECIPIENT_DECLINED":
        outcome = "DECLINED"
    elif offer.status == "EXPIRED" and offer.close_reason == "TTL_ELAPSED":
        outcome = "EXPIRED"
    elif offer.status == "INVALIDATED":
        outcome = ("LEFT" if offer.close_reason == "WAITLIST_ENTRY_NOT_ACTIVE"
                   and offer.leave_requested_at is not None else "INVALIDATED")
    else:
        return None
    return TerminalDelivery(
        offer.id, offer.waitlist_entry_id, attempt.operation_id, attempt.queue_processing_id,
        offer.status, offer.close_reason, offer.closed_at, offer.leave_requested_at, outcome,
    )


def _record_success(session_factory: Callable[[], Session], work: TerminalDelivery) -> None:
    with session_factory() as db, db.begin():
        operation = db.scalar(select(QueueProcessingOperation).where(
            QueueProcessingOperation.id == work.queue_processing_id,
        ).with_for_update().execution_options(populate_existing=True))
        attempt = db.scalar(select(QueueSelectionAttempt).where(
            QueueSelectionAttempt.operation_id == work.operation_id,
        ).with_for_update().execution_options(populate_existing=True))
        offer = db.scalar(select(Offer).where(Offer.id == work.offer_id)
                          .with_for_update().execution_options(populate_existing=True))
        if attempt is not None and attempt.reconciliation_status == "DONE":
            return
        if (operation is None or attempt is None or offer is None
                or _delivery(offer, attempt) != work
                or operation.resource_id != offer.resource_id
                or operation.queue_start != offer.queue_start or operation.queue_end != offer.queue_end):
            raise internal_dependency_unavailable()
        # Delivery completion never reopens an ended operation or creates an attempt.
        attempt.reconciliation_status = "DONE"


def run_terminal_delivery_pass(
    session_factory: Callable[[], Session], client: httpx.Client, settings: Settings,
) -> None:
    """Keep REQUIRED on any failure; peer implementation is not verified here."""
    with session_factory() as db:
        rows = db.execute(select(Offer, QueueSelectionAttempt).join(
            QueueSelectionAttempt, QueueSelectionAttempt.operation_id == Offer.selection_operation_id,
        ).where(
            Offer.status.in_(("DECLINED", "EXPIRED", "INVALIDATED")),
            Offer.ready_at.is_not(None), Offer.acknowledged_at.is_not(None),
            QueueSelectionAttempt.reconciliation_status == "REQUIRED",
        ).order_by(Offer.id)).all()
        pending = [work for offer, attempt in rows if (work := _delivery(offer, attempt)) is not None]
    for work in pending:
        body = {"operationId": str(work.operation_id), "entryId": str(work.entry_id),
                "offerId": str(work.offer_id), "outcome": work.outcome}
        try:
            payload = _request(client, settings, "waitlist", "POST", "waitlists/close-offer", body=body)
            statuses = ("CANCELLED",) if work.outcome in ("DECLINED", "LEFT") else (
                "CANCELLED", "OFFER_EXPIRED",
            )
            if not any(payload == {**body, "status": status} for status in statuses):
                raise internal_dependency_unavailable()
            _record_success(session_factory, work)
        except (HTTPException, SQLAlchemyError) as exc:
            logger.warning("Terminal delivery remains pending for offer %s (%s)",
                           work.offer_id, type(exc).__name__)
