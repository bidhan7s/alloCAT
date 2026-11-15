"""Internal offered-entry leave contract, separate from bearer-authenticated claims."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.internal_auth import require_waitlist_service
from app.modules.reservations.errors import ReservationContractRoute
from app.modules.reservations.offer_leave import record_offer_leave
from app.modules.reservations.offer_leave_schemas import OfferLeaveBody, OfferLeaveResult

router = APIRouter(
    prefix="/api/v1/internal/offers", route_class=ReservationContractRoute,
    dependencies=[Depends(require_waitlist_service)],
)


@router.post("/{offer_id}/leave", response_model=OfferLeaveResult)
def leave_offer(
    offer_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    body: OfferLeaveBody, db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    return record_offer_leave(db, offer_id, body.operation_id, int(body.entry_id), int(body.user_id))
