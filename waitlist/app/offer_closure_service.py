"""Receive committed offer outcomes without changing selection or acknowledgment history."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.errors import waitlist_error
from app.internal_schemas import OfferClosureOutcome
from app.models import WaitlistEntry
from app.offer_binding import offered_binding
from app.repository import get_entry_for_update


def _bound_entry(
    session: Session, operation_id: UUID, entry_id: int, offer_id: int,
) -> WaitlistEntry:
    entry = get_entry_for_update(session, entry_id)
    if entry is None:
        raise waitlist_error(409, "OPERATION_CONFLICT", "The offer binding does not match.")
    binding = offered_binding(session, entry)
    if binding.operation_id != operation_id or binding.offer_id != offer_id:
        raise waitlist_error(409, "OPERATION_CONFLICT", "The offer binding does not match.")
    return entry


def close_offer(
    session: Session, operation_id: UUID, entry_id: int, offer_id: int,
    outcome: OfferClosureOutcome,
) -> dict[str, str]:
    """Close a matching offered entry once; terminal retries preserve timestamps."""
    targets = {"DECLINED": "CANCELLED", "LEFT": "CANCELLED",
               "EXPIRED": "OFFER_EXPIRED", "INVALIDATED": "OFFER_EXPIRED"}
    try:
        if outcome not in targets:
            raise waitlist_error(422, "VALIDATION_ERROR", "The offer outcome is invalid.")
        entry = _bound_entry(session, operation_id, entry_id, offer_id)
        target = targets[outcome]
        if entry.status == "OFFERED":
            entry.status = target
        elif entry.status != target and not (
            entry.status == "CANCELLED" and outcome in ("EXPIRED", "INVALIDATED")
        ):
            raise waitlist_error(
                409, "WAITLIST_ENTRY_NOT_ACTIVE", "The offered entry is no longer active.",
            )
        result = {"operationId": str(operation_id), "entryId": str(entry_id),
                  "offerId": str(offer_id), "outcome": outcome, "status": entry.status}
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise


def read_offer_state(
    session: Session, operation_id: UUID, entry_id: int, offer_id: int,
) -> dict[str, str]:
    """Read current bound state under the same entry lock, without replaying history."""
    try:
        entry = _bound_entry(session, operation_id, entry_id, offer_id)
        if entry.status not in ("OFFERED", "CLAIMED", "CANCELLED", "OFFER_EXPIRED"):
            raise waitlist_error(
                409, "WAITLIST_ENTRY_NOT_ACTIVE", "The offered entry is no longer active.",
            )
        result = {"operationId": str(operation_id), "entryId": str(entry_id),
                  "offerId": str(offer_id), "status": entry.status}
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise
