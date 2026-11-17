"""Authenticated notification list and mark-read endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.accounts import CurrentAccount
from app.auth import get_current_account
from app.core.db import get_db
from app.modules.notifications.schemas import NotificationItem, NotificationsResponse
from app.modules.notifications.service import list_notifications, mark_notification_read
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


@notifications_router.patch("/{notification_id}/read", response_model=NotificationItem)
def read_notification(
    notification_id: Annotated[int, Path(gt=0, le=MAX_ID)],
    account: Annotated[CurrentAccount, Depends(get_current_account)],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationItem:
    """Mark an owned notification read without changing an existing read time."""
    return mark_notification_read(db, int(account.id), notification_id)
