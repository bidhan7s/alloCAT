"""Resolve an offered entry's immutable selection and acknowledgment history."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import waitlist_error
from app.internal_schemas import QueueAcknowledgmentResponse, QueueSelectionResponse
from app.models import WaitlistEntry, WaitlistOperation
from app.repository import read_operation


@dataclass(frozen=True)
class OfferBinding:
    operation_id: UUID
    entry_id: int
    offer_id: int
    user_id: int


def offered_binding(session: Session, entry: WaitlistEntry) -> OfferBinding:
    """Validate the saved tuple and original queue against the current entry."""
    acknowledgment = session.scalar(select(WaitlistOperation).where(
        WaitlistOperation.operation_type == "ACKNOWLEDGE",
        WaitlistOperation.entry_id == entry.id,
        WaitlistOperation.http_status == 200,
    ))
    try:
        if acknowledgment is None:
            raise ValueError("No successful acknowledgment")
        selection = read_operation(session, "SELECT", acknowledgment.operation_id)
        if selection is None or selection.http_status != 200 or selection.entry_id != entry.id:
            raise ValueError("No matching selection")
        saved = QueueAcknowledgmentResponse.model_validate(acknowledgment.response_payload)
        selected = QueueSelectionResponse.model_validate(selection.response_payload)
        candidate = selected.entry
        expected = {"operationId": str(acknowledgment.operation_id),
                    "entryId": str(entry.id), "offerId": str(acknowledgment.offer_id)}
        if (
            acknowledgment.request_payload != expected
            or str(saved.operation_id) != expected["operationId"]
            or saved.entry_id != expected["entryId"] or saved.offer_id != expected["offerId"]
            or selected.operation_id != acknowledgment.operation_id or candidate is None
            or candidate.id != str(entry.id) or candidate.user_id != str(entry.user_id)
            or candidate.resource_id != str(entry.resource_id)
            or candidate.desired_start != entry.desired_start
            or candidate.desired_end != entry.desired_end
        ):
            raise ValueError("Mismatched saved binding")
        return OfferBinding(acknowledgment.operation_id, entry.id,
                            int(saved.offer_id), entry.user_id)
    except (ValueError, ValidationError) as exc:
        raise waitlist_error(
            409, "OPERATION_CONFLICT", "The entry does not match a saved offer selection.",
        ) from exc
