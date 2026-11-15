"""Atomic offer acceptance; queue coordination is supplied at the boundary."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.models import (
    Offer,
    QueueProcessingOperation,
    QueueSelectionAttempt,
    Reservation,
    ResourceAllocation,
)
from app.modules.reservations.account_limit import enforce_account_reservation_limit
from app.modules.reservations.errors import reservation_error
from app.modules.reservations.schemas import reservation_json
from app.modules.reservations.service import (
    CHECKIN_GRACE_MINUTES,
    BookingResource,
)

MIN_CLAIM_REMAINING_MINUTES = 15

ClaimCoordinationCheck = Callable[[Session, Offer], None]


def utc_now() -> datetime:
    return datetime.now(UTC)


def _owned_offer(db: Session, user_id: int, offer_id: int, *, lock: bool = False) -> Offer:
    statement = select(Offer).where(Offer.id == offer_id, Offer.user_id == user_id)
    if lock:
        statement = statement.with_for_update()
    offer = db.scalar(statement.execution_options(populate_existing=True))
    if offer is None:
        raise reservation_error(404, "OFFER_NOT_FOUND", "That offer could not be found.")
    return offer


def _saved_claim(db: Session, offer: Offer) -> dict[str, str] | None:
    if offer.status != "CLAIMED":
        return None
    reservation = db.scalar(select(Reservation).where(
        Reservation.offer_id == offer.id,
    ).execution_options(populate_existing=True))
    if (reservation is None or reservation.user_id != offer.user_id
            or reservation.resource_id != offer.resource_id):
        raise RuntimeError("Claimed offer has no matching reservation")
    return reservation_json(reservation)


def _claim_once(
    db: Session, user_id: int, offer_id: int, *,
    get_resource: Callable[[int], BookingResource | None],
    check_coordination: ClaimCoordinationCheck,
    clock: Callable[[], datetime],
) -> dict[str, str]:
    offer = _owned_offer(db, user_id, offer_id)
    saved = _saved_claim(db, offer)
    if saved is not None:
        return saved

    resource = get_resource(offer.resource_id)
    if resource is None or resource.status != "ACTIVE":
        raise reservation_error(409, "RESOURCE_UNAVAILABLE", "This resource is not available for booking.")
    if resource.id != offer.resource_id or resource.kind not in ("ROOM", "EQUIPMENT"):
        raise reservation_error(503, "RESOURCE_SERVICE_UNAVAILABLE", "Resource information is unavailable. Please retry.")

    try:
        enforce_account_reservation_limit(db, user_id)
    except HTTPException as exc:
        if not isinstance(exc.detail, dict) or exc.detail.get("code") != "RESERVATION_LIMIT_REACHED":
            raise
        # The previous request may have filled the cap while this request waited.
        saved = _saved_claim(db, _owned_offer(db, user_id, offer_id))
        if saved is not None:
            return saved
        raise

    operation_id = db.scalar(select(QueueSelectionAttempt.queue_processing_id).where(
        QueueSelectionAttempt.operation_id == offer.selection_operation_id,
    ))
    operation = db.scalar(select(QueueProcessingOperation).where(
        QueueProcessingOperation.id == operation_id,
    ).with_for_update().execution_options(populate_existing=True))
    if operation is None:
        raise RuntimeError("Offer has no queue processing operation")
    offer = _owned_offer(db, user_id, offer_id, lock=True)
    saved = _saved_claim(db, offer)
    if saved is not None:
        return saved
    if offer.status != "PENDING":
        raise reservation_error(409, "OFFER_NOT_CLAIMABLE", "This offer cannot be accepted.")

    # Must reject recorded leaves under this same offer lock. The production
    # dependency fails closed until the coordinated leave contract is installed.
    check_coordination(db, offer)
    hold = db.scalar(select(ResourceAllocation).where(
        ResourceAllocation.offer_id == offer.id,
        ResourceAllocation.released_at.is_(None),
    ).with_for_update().execution_options(populate_existing=True))
    if (hold is None or hold.resource_id != offer.resource_id
            or hold.start_time != offer.start_time or hold.end_time != offer.end_time):
        raise RuntimeError("Pending offer has no matching protected allocation")

    now = clock()
    if offer.expires_at is None or now >= offer.expires_at:
        raise reservation_error(409, "OFFER_EXPIRED", "This offer has expired.")
    start = offer.start_time
    if now >= offer.queue_start:
        if offer.end_time - now < timedelta(minutes=MIN_CLAIM_REMAINING_MINUTES):
            raise reservation_error(
                409, "INSUFFICIENT_TIME",
                "At least 15 minutes must remain to accept this offer.",
            )
        start = now

    reservation = Reservation(
        user_id=user_id, resource_id=offer.resource_id, offer_id=offer.id,
        start_time=start, end_time=offer.end_time, status="CONFIRMED",
        checkin_deadline=(start + timedelta(minutes=CHECKIN_GRACE_MINUTES)
                          if resource.kind == "ROOM" else None),
    )
    db.add(reservation)
    db.flush()
    # One statement preserves the immediate owner check and composite foreign keys.
    db.execute(update(ResourceAllocation).where(ResourceAllocation.id == hold.id).values(
        offer_id=None, reservation_id=reservation.id,
        start_time=reservation.start_time, end_time=reservation.end_time,
    ).execution_options(synchronize_session=False))
    offer.status, offer.claimed_at = "CLAIMED", now
    attempt = db.get(QueueSelectionAttempt, offer.selection_operation_id)
    if attempt is None:
        raise RuntimeError("Offer has no selection attempt")
    attempt.reconciliation_status = "REQUIRED"
    db.flush()
    return reservation_json(reservation)


def claim_offer(
    db: Session, user_id: int, offer_id: int, *,
    get_resource: Callable[[int], BookingResource | None],
    check_coordination: ClaimCoordinationCheck,
    clock: Callable[[], datetime] = utc_now,
) -> dict[str, str]:
    """Commit one claim or replay its reservation; rollback every failed attempt."""
    for attempt in range(2):
        try:
            result = _claim_once(
                db, user_id, offer_id, get_resource=get_resource,
                check_coordination=check_coordination, clock=clock,
            )
            db.commit()
            return result
        except (DisconnectionError, InterfaceError, OperationalError, TimeoutError) as exc:
            db.rollback()
            if attempt == 0 and getattr(getattr(exc, "orig", None), "sqlstate", None) == "40P01":
                continue
            error = reservation_error(503, "CLAIM_STORAGE_UNAVAILABLE", "Your claim could not be completed. Please retry.")
            error.detail["retryable"] = True
            error.headers = {"Retry-After": "5"}
            raise error from exc
        except Exception:
            db.rollback()
            raise
    raise RuntimeError("Claim retry did not finish")
