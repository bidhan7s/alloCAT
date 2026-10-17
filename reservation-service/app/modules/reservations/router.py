"""HTTP endpoints for booking and personal reservation history."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.db import get_db, settings
from app.modules.reservations.dependencies import (
    BookingContext,
    PersonalReservationsContext,
    get_booking_context,
    get_personal_reservations_context,
)
from app.modules.reservations.errors import ReservationContractRoute
from app.modules.reservations.schemas import (
    PersonalReservationsResponse,
    ReservationCreated,
    ReservationCreateBody,
)
from app.modules.reservations.service import create_reservation, get_personal_reservations


reservations_router = APIRouter(
    prefix="/api/v1/reservations",
    tags=["reservations"],
    route_class=ReservationContractRoute,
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
