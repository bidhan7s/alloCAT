"""Durable recipient notifications owned by the Reservation service."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, Identity, Index, String,
    UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # The backend owns accounts; no cross-service foreign key is needed.
    user_id: Mapped[int] = mapped_column(BigInteger)
    event_type: Mapped[str] = mapped_column(String(32))
    # Reservation ID for booking/reminder events; offer ID for OFFER_READY.
    event_id: Mapped[int] = mapped_column(BigInteger)
    # Snapshot of event content, not permission to perform a booking action.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint(
            "user_id", "event_type", "event_id",
            name="uq_notifications_recipient_event",
        ),
        CheckConstraint(
            "event_type IN ('BOOKING_CONFIRMED', 'OFFER_READY', 'ROOM_CHECKIN_REMINDER')",
            name="ck_notifications_event_type",
        ),
        CheckConstraint("user_id > 0 AND event_id > 0", name="ck_notifications_positive_ids"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_notifications_payload"),
        CheckConstraint(
            "isfinite(created_at) AND "
            "(read_at IS NULL OR (isfinite(read_at) AND read_at >= created_at))",
            name="ck_notifications_read_time",
        ),
        Index("ix_notifications_user_created", "user_id", "created_at", "id"),
    )
