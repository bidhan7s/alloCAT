"""Reservation model for the implemented portion of the primary schema.

One table per model file — team convention. Its capacity claim lives in
models/allocation.py; booking inserts both rows in one transaction (see
specs/reservation-rules.md).
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:  # avoid runtime circular import; resolved from the registry
    from app.models.allocation import ResourceAllocation

# docs/database-schema.md — the full vocabulary; Sprint 1 writes only CONFIRMED.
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
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("resources.id", ondelete="RESTRICT")
    )
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(20), default="CONFIRMED", server_default="CONFIRMED"
    )
    checkin_deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=FetchedValue(), server_onupdate=FetchedValue()
    )
    # The FK is added by the Sprint-2 migration that creates offers.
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

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="ck_reservations_time_order"),
        CheckConstraint("isfinite(start_time) AND isfinite(end_time)",
                        name="ck_reservations_finite_times"),
        CheckConstraint("status <> 'CANCELLED' OR cancelled_at IS NOT NULL",
                        name="ck_reservations_cancelled_at"),
        CheckConstraint("status <> 'NO_SHOW' OR no_show_at IS NOT NULL",
                        name="ck_reservations_no_show_at"),
        CheckConstraint("status <> 'COMPLETED' OR completed_at IS NOT NULL",
                        name="ck_reservations_completed_at"),
        UniqueConstraint("id", "resource_id", "start_time", "end_time",
                         name="uq_reservations_allocation_target"),
        CheckConstraint(
            "status IN ('CONFIRMED', 'AWAITING_CHECKIN', 'ACTIVE', 'COMPLETED', "
            "'CANCELLED', 'NO_SHOW', 'EXPIRED')",
            name="ck_reservations_status",
        ),
        Index("ix_reservations_resource_start", "resource_id", "start_time"),
        Index("ix_reservations_user_start", "user_id", "start_time"),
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
