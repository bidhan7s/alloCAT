"""Durable work created when a reservation releases capacity."""

from datetime import datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKeyConstraint, Identity,
    Index, String, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class QueueProcessingOperation(Base):
    __tablename__ = "queue_processing_operations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source_reservation_id: Mapped[int] = mapped_column(BigInteger)
    release_reason: Mapped[str] = mapped_column(String(20))
    resource_id: Mapped[int] = mapped_column(BigInteger)
    queue_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    queue_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    protected_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    protected_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(20), default="PROCESSING", server_default="PROCESSING"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_reason: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (
        ForeignKeyConstraint(
            ["source_reservation_id"], ["reservations.id"],
            name="fk_queue_processing_source", ondelete="RESTRICT",
        ),
        UniqueConstraint("source_reservation_id", name="uq_queue_processing_source"),
        UniqueConstraint(
            "id", "resource_id", "protected_start", "protected_end",
            name="uq_queue_processing_allocation_target",
        ),
        CheckConstraint(
            "release_reason IN ('CANCELLATION', 'NO_SHOW')",
            name="ck_queue_processing_release_reason",
        ),
        CheckConstraint(
            "queue_end > queue_start AND isfinite(queue_start) AND isfinite(queue_end)",
            name="ck_queue_processing_queue_times",
        ),
        CheckConstraint(
            "(protected_start IS NULL AND protected_end IS NULL "
            "AND status = 'CLOSED' AND close_reason IN ('INTERVAL_ENDED', 'INSUFFICIENT_TIME')) OR "
            "(protected_start IS NOT NULL AND protected_end IS NOT NULL "
            "AND isfinite(protected_start) AND isfinite(protected_end) "
            "AND protected_start >= queue_start AND protected_end = queue_end "
            "AND protected_end > protected_start)",
            name="ck_queue_processing_protected_times",
        ),
        CheckConstraint(
            "status IN ('PROCESSING', 'AWAITING_ACK', 'COMPLETED', 'CLOSED')",
            name="ck_queue_processing_status",
        ),
        CheckConstraint(
            "(status IN ('PROCESSING', 'AWAITING_ACK') "
            "AND finished_at IS NULL AND close_reason IS NULL) OR "
            "(status = 'COMPLETED' AND finished_at IS NOT NULL AND close_reason IS NULL) OR "
            "(status = 'CLOSED' AND finished_at IS NOT NULL AND close_reason IS NOT NULL "
            "AND close_reason IN ('QUEUE_EXHAUSTED', 'INTERVAL_ENDED', "
            "'INSUFFICIENT_TIME', 'RESOURCE_INELIGIBLE'))",
            name="ck_queue_processing_finish",
        ),
        Index(
            "ix_queue_processing_unfinished", "created_at",
            postgresql_where=text("status IN ('PROCESSING', 'AWAITING_ACK')"),
        ),
    )
