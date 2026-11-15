"""Deliver committed claim outcomes without holding database locks over HTTP."""

import logging
from collections.abc import Callable

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.internal_clients import _request, internal_dependency_unavailable
from app.models import Offer, QueueSelectionAttempt

logger = logging.getLogger(__name__)


def run_claim_delivery_pass(
    session_factory: Callable[[], Session], client: httpx.Client, settings: Settings,
) -> None:
    with session_factory() as db:
        pending = db.execute(select(
            Offer.id, Offer.waitlist_entry_id, Offer.selection_operation_id,
        ).join(QueueSelectionAttempt, QueueSelectionAttempt.operation_id == Offer.selection_operation_id
        ).where(Offer.status == "CLAIMED", QueueSelectionAttempt.reconciliation_status == "REQUIRED")
          .order_by(Offer.id)).all()
    for offer_id, entry_id, operation_id in pending:
        body = {"operationId": str(operation_id), "entryId": str(entry_id), "offerId": str(offer_id)}
        try:
            payload = _request(client, settings, "waitlist", "POST", "waitlists/claim", body=body)
            if payload != {**body, "status": "CLAIMED"}:
                raise internal_dependency_unavailable()
            with session_factory() as db, db.begin():
                attempt = db.get(QueueSelectionAttempt, operation_id, with_for_update=True)
                if attempt is not None and attempt.reconciliation_status == "REQUIRED":
                    attempt.reconciliation_status = "DONE"
        except (HTTPException, SQLAlchemyError) as exc:
            # A failed delivery never undoes an accepted reservation. Keep REQUIRED.
            logger.warning("Claim delivery remains pending for offer %s (%s)", offer_id, type(exc).__name__)
