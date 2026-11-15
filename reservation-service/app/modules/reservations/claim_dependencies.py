"""Claim coordination boundary while the Waitlist integration is pending."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import Offer
from app.modules.reservations.errors import reservation_error
from app.modules.reservations.offer_claims import ClaimCoordinationCheck


def _coordination_unavailable(_db: Session, _offer: Offer) -> None:
    error = reservation_error(
        503, "CLAIM_COORDINATION_UNAVAILABLE",
        "Offer acceptance is not available yet. Please retry later.",
    )
    error.detail["retryable"] = True
    error.headers = {"Retry-After": "5"}
    raise error


def _check_recorded_leave(_db: Session, offer: Offer) -> None:
    if offer.leave_requested_at is not None:
        raise reservation_error(409, "WAITLIST_ENTRY_NOT_ACTIVE", "You have left this waitlist entry.")


def get_claim_coordination_check(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ClaimCoordinationCheck:
    """Enable only after coordinated leave cutover and retained offer preflight."""
    return _check_recorded_leave if settings.reservation_claims_enabled else _coordination_unavailable
