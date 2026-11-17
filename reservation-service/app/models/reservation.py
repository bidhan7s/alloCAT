"""Reservation records owned by the Reservation service."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    FetchedValue,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:
    from app.models.allocation import ResourceAllocation
    from app.models.check_in import CheckIn

RESERVATION_STATUSES = (
    "CONFIRMED",
    "AWAITING_CHECKIN",
    "ACTIVE",
    "COMPLETED",
    "CANCELLED",
    "NO_SHOW",
    "EXPIRED",
)


class Reservation(Base):
    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # IDs reference backend-owned records. API validation is added in SCRUM-71.
    user_id: Mapped[int] = mapped_column(BigInteger)
    resource_id: Mapped[int] = mapped_column(BigInteger)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(20), default="CONFIRMED", server_default="CONFIRMED"
    )
    # Check-in and no-show processing must use this same stored deadline.
    checkin_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Saved with new bookings; cleared atomically when their notice is stored.
    booking_notification_pending: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    booking_notification_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Preserve the existing column even though offers are outside this task.
    offer_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    no_show_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    allocation: Mapped["ResourceAllocation | None"] = relationship(
        back_populates="reservation", passive_deletes="all"
    )
    check_in: Mapped["CheckIn | None"] = relationship(
        back_populates="reservation", uselist=False, passive_deletes="all"
    )

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="ck_reservations_time_order"),
        CheckConstraint(
            "isfinite(start_time) AND isfinite(end_time)",
            name="ck_reservations_finite_times",
        ),
        CheckConstraint(
            "status <> 'CANCELLED' OR cancelled_at IS NOT NULL",
            name="ck_reservations_cancelled_at",
        ),
        CheckConstraint(
            "status <> 'NO_SHOW' OR no_show_at IS NOT NULL",
            name="ck_reservations_no_show_at",
        ),
        CheckConstraint(
            "status <> 'COMPLETED' OR completed_at IS NOT NULL",
            name="ck_reservations_completed_at",
        ),
        UniqueConstraint(
            "id", "resource_id", "start_time", "end_time",
            name="uq_reservations_allocation_target",
        ),
        CheckConstraint(
            "status IN ('CONFIRMED', 'AWAITING_CHECKIN', 'ACTIVE', 'COMPLETED', "
            "'CANCELLED', 'NO_SHOW', 'EXPIRED')",
            name="ck_reservations_status",
        ),
        Index("ix_reservations_resource_start", "resource_id", "start_time"),
        Index("ix_reservations_user_start", "user_id", "start_time"),
        Index(
            "ix_reservations_pending_notification", "id",
            postgresql_where=text("booking_notification_pending IS TRUE"),
        ),
        Index(
            "ix_reservations_checkin_deadline_pending",
            "checkin_deadline",
            postgresql_where=text("status IN ('CONFIRMED', 'AWAITING_CHECKIN')"),
        ),
        Index(
            "ix_reservations_user_no_show",
            "user_id",
            "no_show_at",
            postgresql_where=text("no_show_at IS NOT NULL"),
        ),
    )
