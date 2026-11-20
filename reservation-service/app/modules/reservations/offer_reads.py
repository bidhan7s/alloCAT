"""Read the current offers for an authenticated recipient."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Offer
from app.modules.reservations.schemas import PendingOfferItem, PersonalOffersResponse


def list_pending_offers(db: Session, user_id: int) -> PersonalOffersResponse:
    now = datetime.now(UTC)
    offers = db.execute(
        select(Offer.id, Offer.waitlist_entry_id, Offer.start_time, Offer.end_time, Offer.expires_at)
        .where(
            Offer.user_id == user_id,
            Offer.status == "PENDING",
            Offer.expires_at > now,
            Offer.leave_requested_at.is_(None),
        )
        .order_by(Offer.expires_at, Offer.id)
    )
    items: list[PendingOfferItem] = []
    for offer_id, entry_id, start_time, end_time, expires_at in offers:
        # The expiry predicate excludes NULL timestamps.
        assert expires_at is not None
        items.append(PendingOfferItem(
            offer_id=str(offer_id), waitlist_entry_id=str(entry_id),
            start_time=start_time, end_time=end_time, expires_at=expires_at,
        ))
    return PersonalOffersResponse(items=items)
