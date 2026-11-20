"""HTTP endpoints for booking, history, cancellation, and availability."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.accounts import CurrentAccount
from app.auth import get_current_account, require_student
from app.core.db import get_db, settings
from app.modules.reservations.account_limit import MAXIMUM_ACCOUNT_RESERVATIONS
from app.modules.reservations.availability import unavailable_resource_ids
from app.modules.reservations.availability_schemas import (
    AvailabilityItem,
    AvailabilityRequest,
    AvailabilityResponse,
)
from app.modules.reservations.claim_dependencies import get_claim_coordination_check
from app.modules.reservations.dependencies import (
    BookingContext,
    CancellationContext,
    CheckInContext,
    PersonalReservationsContext,
    get_booking_context,
    get_cancellation_context,
    get_checkin_context,
    get_personal_reservations_context,
)
from app.modules.reservations.errors import ReservationContractRoute, reservation_error
from app.modules.reservations.offer_claims import ClaimCoordinationCheck, claim_offer
from app.modules.reservations.offer_decline_schemas import OfferDeclined
from app.modules.reservations.offer_declines import decline_offer
from app.modules.reservations.offer_details import get_offer_details
from app.modules.reservations.offer_reads import list_pending_offers
from app.modules.reservations.qr import generate_room_qr_svg
from app.modules.reservations.schemas import (
    MAX_RESOURCE_ID,
    BookingRulesResponse,
    OfferDetails,
    PersonalOffersResponse,
    PersonalReservationsResponse,
    ReservationCancelled,
    ReservationCheckedIn,
    ReservationCheckInBody,
    ReservationCreateBody,
    ReservationCreated,
)
from app.modules.reservations.service import (
    MIN_DURATION_MINUTES,
    cancel_reservation,
    check_in_reservation,
    create_reservation,
    get_personal_reservations,
)

reservations_router = APIRouter(
    prefix="/api/v1/reservations",
    tags=["reservations"],
    route_class=ReservationContractRoute,
)


@reservations_router.get(
    "/rooms/{resource_id}/qr",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def room_qr(
    resource_id: Annotated[int, Path(gt=0, le=MAX_RESOURCE_ID)],
    context: Annotated[BookingContext, Depends(get_booking_context)],
) -> Response:
    """Render a static room QR for an authenticated student or administrator."""
    resource = context.get_resource(resource_id)
    if resource is None:
        raise reservation_error(404, "RESOURCE_NOT_FOUND", "That resource could not be found.")
    if resource.kind != "ROOM":
        raise reservation_error(409, "RESOURCE_NOT_ROOM", "Only rooms have room QR codes.")
    return Response(content=generate_room_qr_svg(resource_id), media_type="image/svg+xml")


@reservations_router.get("/booking-rules", response_model=BookingRulesResponse)
def booking_rules(
    _account: Annotated[CurrentAccount, Depends(get_current_account)],
) -> BookingRulesResponse:
    """Expose the current booking limits to Waitlist without a second policy store."""
    return BookingRulesResponse(
        minimum_duration_minutes=MIN_DURATION_MINUTES,
        maximum_duration_minutes=settings.reservation_max_duration_minutes,
        advance_days=settings.reservation_advance_days,
        maximum_account_reservations=MAXIMUM_ACCOUNT_RESERVATIONS,
    )


@reservations_router.post("/availability", response_model=AvailabilityResponse)
def availability(
    body: AvailabilityRequest,
    _account: Annotated[CurrentAccount, Depends(get_current_account)],
    db: Annotated[Session, Depends(get_db)],
) -> AvailabilityResponse:
    """Check allocation claims for a verified student or administrator."""
    try:
        blocked = unavailable_resource_ids(
            db, body.resource_ids, start_time=body.start_time, end_time=body.end_time,
        )
    except (DisconnectionError, InterfaceError, OperationalError, TimeoutError) as exc:
        error = reservation_error(
            503, "AVAILABILITY_CHECK_UNAVAILABLE",
            "Availability could not be checked. Please try again.",
        )
        error.detail["retryable"] = True
        error.headers = {"Retry-After": "5"}
        raise error from exc

    return AvailabilityResponse(
        start_time=body.start_time,
        end_time=body.end_time,
        items=[
            AvailabilityItem(resource_id=str(resource_id), is_available=resource_id not in blocked)
            for resource_id in body.resource_ids
        ],
    )


@reservations_router.get("", response_model=PersonalReservationsResponse)
def personal_reservations(
    context: Annotated[
        PersonalReservationsContext, Depends(get_personal_reservations_context)
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PersonalReservationsResponse:
    """Return reservation history for the verified current booking account."""
    return get_personal_reservations(
        db,
        context.user_id,
        get_resource=context.get_resource,
    )


@reservations_router.get("/offers")
def personal_offers(
    account: Annotated[CurrentAccount, Depends(require_student)],
    db: Annotated[Session, Depends(get_db)],
) -> PersonalOffersResponse:
    """Return this student's pending offers and their stored deadlines."""
    return list_pending_offers(db, int(account.id))


@reservations_router.get("/offers/{offer_id}", response_model=OfferDetails)
def offer_details(
    offer_id: Annotated[int, Path(gt=0, le=MAX_RESOURCE_ID)],
    account: Annotated[CurrentAccount, Depends(get_current_account)],
    db: Annotated[Session, Depends(get_db)],
) -> OfferDetails:
    """Show only the signed-in recipient's ready offer, including closed history."""
    return get_offer_details(db, int(account.id), offer_id)


@reservations_router.post(
    "/offers/{offer_id}/claim",
    status_code=status.HTTP_200_OK,
    response_model=ReservationCreated,
)
def claim(
    offer_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    context: Annotated[BookingContext, Depends(get_booking_context)],
    check_coordination: Annotated[ClaimCoordinationCheck, Depends(get_claim_coordination_check)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Accept an owned offer or replay its saved reservation."""
    return claim_offer(
        db, context.user_id, offer_id, get_resource=context.get_resource,
        check_coordination=check_coordination,
    )


@reservations_router.post("/offers/{offer_id}/decline", response_model=OfferDeclined)
def decline(
    offer_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    context: Annotated[CancellationContext, Depends(get_cancellation_context)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Decline an owned offer or replay its saved decline."""
    return decline_offer(db, context.user_id, offer_id)


@reservations_router.post(
    "/{reservation_id}/cancel",
    status_code=status.HTTP_200_OK,
    response_model=ReservationCancelled,
)
def cancel(
    reservation_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    context: Annotated[CancellationContext, Depends(get_cancellation_context)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Cancel a future confirmed reservation owned by the verified booking account."""
    return cancel_reservation(db, context.user_id, reservation_id)


@reservations_router.post(
    "/{reservation_id}/check-in",
    status_code=status.HTTP_200_OK,
    response_model=ReservationCheckedIn,
)
def check_in(
    reservation_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    body: ReservationCheckInBody,
    context: Annotated[CheckInContext, Depends(get_checkin_context)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Pass the verified owner and scanned payload to the atomic service."""
    return check_in_reservation(
        db, context.user_id, reservation_id, body.qr_payload,
        get_resource=context.get_resource,
    )


@reservations_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ReservationCreated,
)
def book(
    body: ReservationCreateBody,
    context: Annotated[BookingContext, Depends(get_booking_context)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Create a reservation owned by the authenticated user."""
    return create_reservation(
        db,
        context.user_id,
        body,
        get_resource=context.get_resource,
        settings=settings,
    )
