"""Read current offer details without changing offers or protected capacity."""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.models import Offer
from app.modules.reservations.errors import reservation_error
from app.modules.reservations.schemas import OfferDetails


def get_offer_details(
    db: Session, user_id: int, offer_id: int, *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> OfferDetails:
    try:
        offer = db.scalar(select(Offer).where(
            Offer.id == offer_id, Offer.user_id == user_id,
            Offer.ready_at.is_not(None),
        ).execution_options(populate_existing=True))
    except (DisconnectionError, InterfaceError, OperationalError, TimeoutError) as exc:
        error = reservation_error(
            503, "OFFER_CHECK_UNAVAILABLE", "This offer could not be checked. Please retry.",
        )
        error.detail["retryable"] = True
        error.headers = {"Retry-After": "5"}
        raise error from exc
    if offer is None:
        # Do not distinguish a missing offer, another owner, or an unready offer.
        raise reservation_error(404, "OFFER_NOT_FOUND", "That offer could not be found.")
    return OfferDetails(
        id=str(offer.id), resource_id=str(offer.resource_id), status=offer.status,
        start_time=offer.start_time, end_time=offer.end_time,
        ready_at=offer.ready_at, expires_at=offer.expires_at,
        leave_requested_at=offer.leave_requested_at, server_time=clock(),
    )
