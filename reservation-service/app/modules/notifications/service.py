"""List notifications for the authenticated owner."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Notification
from app.modules.notifications.schemas import (
    NotificationsResponse, notification_item,
)


def list_notifications(
    db: Session, user_id: int, *, limit: int, offset: int,
) -> NotificationsResponse:
    records = list(db.scalars(
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit + 1)
        .offset(offset)
    ).all())
    return NotificationsResponse(
        items=[notification_item(item) for item in records[:limit]],
        limit=limit, offset=offset, has_more=len(records) > limit,
    )
