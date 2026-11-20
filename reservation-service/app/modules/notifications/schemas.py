"""Public notification responses, using the service's camelCase convention."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.models import Notification


class NotificationItem(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    event_type: Literal["BOOKING_CONFIRMED", "OFFER_READY", "ROOM_CHECKIN_REMINDER"]
    event_id: str
    payload: dict[str, Any]
    created_at: datetime
    read_at: datetime | None


class NotificationsResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    items: list[NotificationItem]
    limit: int
    offset: int
    has_more: bool
    has_unread: bool


def notification_item(notification: Notification) -> NotificationItem:
    return NotificationItem(
        id=str(notification.id), event_type=notification.event_type,
        event_id=str(notification.event_id), payload=notification.payload,
        created_at=notification.created_at, read_at=notification.read_at,
    )
