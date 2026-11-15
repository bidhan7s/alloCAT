"""Recipient offers backed by Reservation-owned capacity allocations."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Offer(Base):
    __tablename__ = "offers"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    selection_operation_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True))
    waitlist_entry_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    resource_id: Mapped[int] = mapped_column(BigInteger)
    queue_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    queue_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(20), default="AWAITING_ACK", server_default="AWAITING_ACK"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    leave_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_reason: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (
        CheckConstraint(
            "leave_requested_at IS NULL OR (status IN "
            "('PENDING', 'DECLINED', 'EXPIRED', 'INVALIDATED') "
            "AND ready_at IS NOT NULL AND leave_requested_at >= ready_at)",
            name="ck_offers_leave_requested",
        ),
        ForeignKeyConstraint(
            ["selection_operation_id", "waitlist_entry_id", "user_id"],
            ["queue_selection_attempts.operation_id",
             "queue_selection_attempts.selected_entry_id",
             "queue_selection_attempts.selected_user_id"],
            name="fk_offers_selection_candidate", ondelete="RESTRICT",
        ),
        UniqueConstraint("selection_operation_id", name="uq_offers_selection"),
        UniqueConstraint(
            "id", "resource_id", "start_time", "end_time",
            name="uq_offers_allocation_target",
        ),
        CheckConstraint(
            "queue_end > queue_start AND isfinite(queue_start) AND isfinite(queue_end) "
            "AND isfinite(start_time) AND isfinite(end_time) "
            "AND start_time >= queue_start AND end_time = queue_end AND end_time > start_time",
            name="ck_offers_times",
        ),
        CheckConstraint(
            "status IN ('AWAITING_ACK', 'PENDING', 'CLAIMED', 'DECLINED', 'EXPIRED', 'INVALIDATED')",
            name="ck_offers_status",
        ),
        CheckConstraint(
            "(ready_at IS NULL AND expires_at IS NULL "
            "AND status IN ('AWAITING_ACK', 'INVALIDATED')) OR "
            "(ready_at IS NOT NULL AND expires_at IS NOT NULL "
            "AND acknowledged_at IS NOT NULL AND acknowledged_at <= ready_at "
            "AND ready_at >= created_at AND expires_at > ready_at AND expires_at <= end_time "
            "AND status <> 'AWAITING_ACK')",
            name="ck_offers_readiness",
        ),
        CheckConstraint(
            "(status = 'CLAIMED' AND claimed_at IS NOT NULL "
            "AND claimed_at >= ready_at AND claimed_at < expires_at) OR "
            "(status <> 'CLAIMED' AND claimed_at IS NULL)",
            name="ck_offers_claimed_at",
        ),
        CheckConstraint(
            "(status IN ('AWAITING_ACK', 'PENDING', 'CLAIMED') "
            "AND closed_at IS NULL AND close_reason IS NULL) OR "
            "(status IN ('DECLINED', 'EXPIRED', 'INVALIDATED') "
            "AND closed_at IS NOT NULL AND close_reason IS NOT NULL "
            "AND closed_at >= created_at)",
            name="ck_offers_closure",
        ),
        CheckConstraint(
            "close_reason IS NULL OR "
            "(status = 'DECLINED' AND close_reason = 'RECIPIENT_DECLINED') OR "
            "(status = 'EXPIRED' AND close_reason = 'TTL_ELAPSED') OR "
            "(status = 'INVALIDATED' AND close_reason IN ('INTERVAL_ENDED', "
            "'INSUFFICIENT_TIME', 'WAITLIST_ENTRY_NOT_ACTIVE', 'OPERATION_CONFLICT', "
            "'ACCOUNT_INELIGIBLE', 'RESOURCE_INELIGIBLE', 'CAP_REACHED'))",
            name="ck_offers_close_reason",
        ),
        Index(
            "uq_offers_live_entry", "waitlist_entry_id", unique=True,
            postgresql_where=text("status IN ('AWAITING_ACK', 'PENDING')"),
        ),
        Index(
            "ix_offers_pending_expiry", "expires_at",
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index("ix_offers_user_status", "user_id", "status"),
    )
