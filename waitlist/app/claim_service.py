"""Record Reservation's winning claim without rewriting acknowledgment history."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.errors import waitlist_error
from app.offer_binding import offered_binding
from app.repository import get_entry_for_update


def record_claim(session: Session, operation_id: UUID, entry_id: int, offer_id: int) -> dict:
    try:
        entry = get_entry_for_update(session, entry_id)
        if entry is None:
            raise waitlist_error(409, "OPERATION_CONFLICT", "The offer binding does not match.")
        binding = offered_binding(session, entry)
        if binding.operation_id != operation_id or binding.offer_id != offer_id:
            raise waitlist_error(409, "OPERATION_CONFLICT", "The offer binding does not match.")
        if entry.status not in ("OFFERED", "CLAIMED"):
            raise waitlist_error(
                409, "WAITLIST_ENTRY_NOT_ACTIVE", "The offered entry is no longer active.",
            )
        if entry.status == "OFFERED":
            entry.status = "CLAIMED"
        result = {"operationId": str(operation_id), "entryId": str(entry_id),
                  "offerId": str(offer_id), "status": "CLAIMED"}
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise
