"""Authenticated notification listing endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.accounts import CurrentAccount
from app.auth import get_current_account
from app.core.db import get_db
from app.modules.notifications.schemas import NotificationsResponse
from app.modules.notifications.service import list_notifications
from app.modules.reservations.errors import ReservationContractRoute

MAX_ID = 9223372036854775807

notifications_router = APIRouter(
    prefix="/api/v1/notifications", tags=["notifications"],
    route_class=ReservationContractRoute,
)


@notifications_router.get("", response_model=NotificationsResponse)
def notifications(
    account: Annotated[CurrentAccount, Depends(get_current_account)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
) -> NotificationsResponse:
    """List the current account's notifications, newest first."""
    return list_notifications(db, int(account.id), limit=limit, offset=offset)
