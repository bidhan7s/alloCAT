"""Read notifications and atomically record their first read time."""

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Notification
from app.modules.notifications.reminder_policy import reminder_is_visible
from app.modules.notifications.schemas import (
    NotificationItem, NotificationsResponse, notification_item,
)
from app.modules.reservations.errors import reservation_error


def list_notifications(
    db: Session, user_id: int, *, limit: int, offset: int,
) -> NotificationsResponse:
    records = list(db.scalars(
        select(Notification)
        .where(Notification.user_id == user_id, reminder_is_visible(func.clock_timestamp()))
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit + 1)
        .offset(offset)
    ).all())
    return NotificationsResponse(
        items=[notification_item(item) for item in records[:limit]],
        limit=limit, offset=offset, has_more=len(records) > limit,
    )


def mark_notification_read(db: Session, user_id: int, notification_id: int) -> NotificationItem:
    try:
        # One update checks ownership and preserves the first timestamp, even
        # when two requests mark the same notification read concurrently.
        notification = db.scalar(
            update(Notification)
            .where(
                Notification.id == notification_id, Notification.user_id == user_id,
                reminder_is_visible(func.clock_timestamp()),
            )
            .values(read_at=func.coalesce(
                Notification.read_at, func.greatest(func.now(), Notification.created_at),
            ))
            .returning(Notification)
            .execution_options(populate_existing=True)
        )
        if notification is None:
            # Do not reveal whether another account owns this ID.
            raise reservation_error(
                404, "NOTIFICATION_NOT_FOUND", "That notification could not be found.",
            )
        result = notification_item(notification)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
