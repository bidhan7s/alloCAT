"""Waitlist storage; account and resource IDs belong to external services."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    FetchedValue,
    Identity,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

WAITLIST_STATUSES = ("WAITING", "OFFERED", "CLAIMED", "OFFER_EXPIRED", "CANCELLED")
ACTIVE_WAITLIST_STATUSES = ("WAITING", "OFFERED")


class WaitlistEntry(Base):
    __tablename__ = "waitlist_entries"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    resource_id: Mapped[int] = mapped_column(BigInteger)
    desired_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    desired_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(20), default="WAITING", server_default="WAITING"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    __table_args__ = (
        CheckConstraint("user_id > 0", name="ck_waitlist_entries_user_id"),
        CheckConstraint("resource_id > 0", name="ck_waitlist_entries_resource_id"),
        CheckConstraint("desired_end > desired_start", name="ck_waitlist_entries_time_order"),
        CheckConstraint(
            "isfinite(desired_start) AND isfinite(desired_end)",
            name="ck_waitlist_entries_finite_times",
        ),
        CheckConstraint(
            "status IN ('WAITING', 'OFFERED', 'CLAIMED', 'OFFER_EXPIRED', 'CANCELLED')",
            name="ck_waitlist_entries_status",
        ),
        Index(
            "uq_waitlist_entries_active_interval",
            "user_id", "resource_id", "desired_start", "desired_end",
            unique=True,
            postgresql_where=text("status IN ('WAITING', 'OFFERED')"),
        ),
        Index(
            "ix_waitlist_entries_active_queue",
            "resource_id", "desired_start", "desired_end", "created_at", "id",
            postgresql_where=text("status IN ('WAITING', 'OFFERED')"),
        ),
    )
