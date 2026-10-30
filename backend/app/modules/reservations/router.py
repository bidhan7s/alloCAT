"""POST /reservations — booking creation (specs/reservation-rules.md)."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.modules.auth.dependencies import Role, require_roles
from app.modules.reservations.errors import ReservationContractRoute, reservation_error
from app.modules.reservations.schemas import ReservationCreated, ReservationCreateBody
from app.modules.reservations.service import create_reservation
from app.modules.users.models import User


reservations_router = APIRouter(
    prefix="/api/v1/reservations", tags=["reservations"], route_class=ReservationContractRoute
)

Booker = Annotated[User, Depends(require_roles(Role.STUDENT, Role.ADMINISTRATOR))]


@reservations_router.post(
    "", status_code=status.HTTP_201_CREATED, response_model=ReservationCreated
)
def book(
    user: Booker, db: Annotated[Session, Depends(get_db)], body: ReservationCreateBody
) -> dict[str, str]:
    # The same switch selects catalog reads and disables legacy booking writes.
    if settings.catalog_availability_source == "reservation_service":
        raise reservation_error(
            409,
            "RESERVATION_SERVICE_REQUIRED",
            "Bookings are handled by the Reservation service. Use the application booking endpoint.",
        )
    # The owner always comes from the signed-in user, never from the request body.
    return create_reservation(db, user.id, body)
