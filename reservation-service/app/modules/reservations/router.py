"""HTTP endpoints for booking, history, cancellation, and availability."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session

from app.accounts import CurrentAccount
from app.auth import get_current_account
from app.core.db import get_db, settings
from app.modules.reservations.availability import unavailable_resource_ids
from app.modules.reservations.availability_schemas import (
    AvailabilityItem, AvailabilityRequest, AvailabilityResponse,
)
from app.modules.reservations.dependencies import (
    BookingContext,
    CancellationContext,
    PersonalReservationsContext,
    get_booking_context,
    get_cancellation_context,
    get_personal_reservations_context,
)
from app.modules.reservations.errors import ReservationContractRoute, reservation_error
from app.modules.reservations.schemas import (
    PersonalReservationsResponse,
    ReservationCancelled,
    ReservationCreateBody,
    ReservationCreated,
)
from app.modules.reservations.service import (
    cancel_reservation,
    create_reservation,
    get_personal_reservations,
)

reservations_router = APIRouter(
    prefix="/api/v1/reservations",
    tags=["reservations"],
    route_class=ReservationContractRoute,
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
    """Return reservation history for the verified current student."""
    return get_personal_reservations(
        db,
        context.user_id,
        get_resource=context.get_resource,
    )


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
    """Cancel a future confirmed reservation owned by the verified student."""
    return cancel_reservation(db, context.user_id, reservation_id)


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
