"""Persisted requests and results for internal Waitlist selection."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKeyConstraint, Index,
    Integer, String, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class QueueSelectionAttempt(Base):
    __tablename__ = "queue_selection_attempts"

    operation_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    queue_processing_id: Mapped[int] = mapped_column(BigInteger)
    attempt_number: Mapped[int] = mapped_column(Integer)
    excluded_entry_ids: Mapped[list[int]] = mapped_column(
        ARRAY(BigInteger), default=list, server_default=text("'{}'::bigint[]")
    )
    status: Mapped[str] = mapped_column(
        String(20), default="PREPARED", server_default="PREPARED"
    )
    selected_entry_id: Mapped[int | None] = mapped_column(BigInteger)
    selected_user_id: Mapped[int | None] = mapped_column(BigInteger)
    result_code: Mapped[str | None] = mapped_column(String(64))
    reconciliation_status: Mapped[str] = mapped_column(
        String(16), default="NONE", server_default="NONE"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["queue_processing_id"], ["queue_processing_operations.id"],
            name="fk_queue_selection_processing", ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "queue_processing_id", "attempt_number", name="uq_queue_selection_number"
        ),
        UniqueConstraint(
            "operation_id", "selected_entry_id", "selected_user_id",
            name="uq_queue_selection_offer_target",
        ),
        CheckConstraint("attempt_number > 0", name="ck_queue_selection_number"),
        CheckConstraint(
            "status IN ('PREPARED', 'SELECTED', 'OFFER_SAVED', 'ACKNOWLEDGED', "
            "'SKIPPED', 'EMPTY', 'CONFLICT', 'CLOSED')",
            name="ck_queue_selection_status",
        ),
        CheckConstraint(
            "num_nonnulls(selected_entry_id, selected_user_id) IN (0, 2) "
            "AND (selected_entry_id IS NULL OR "
            "(selected_entry_id > 0 AND selected_user_id > 0)) "
            "AND (status NOT IN ('PREPARED', 'EMPTY') OR selected_entry_id IS NULL) "
            "AND (status NOT IN ('SELECTED', 'OFFER_SAVED', 'ACKNOWLEDGED', 'SKIPPED') "
            "OR selected_entry_id IS NOT NULL)",
            name="ck_queue_selection_candidate",
        ),
        CheckConstraint(
            "reconciliation_status IN ('NONE', 'REQUIRED', 'DONE')",
            name="ck_queue_selection_reconciliation",
        ),
        CheckConstraint(
            "(status IN ('PREPARED', 'SELECTED', 'OFFER_SAVED') AND finished_at IS NULL) "
            "OR (status IN ('ACKNOWLEDGED', 'SKIPPED', 'EMPTY', 'CONFLICT', 'CLOSED') "
            "AND finished_at IS NOT NULL)",
            name="ck_queue_selection_finish",
        ),
        Index(
            "uq_queue_selection_unfinished", "queue_processing_id", unique=True,
            postgresql_where=text("status IN ('PREPARED', 'SELECTED', 'OFFER_SAVED')"),
        ),
        Index(
            "ix_queue_selection_reconciliation", "updated_at",
            postgresql_where=text("reconciliation_status = 'REQUIRED'"),
        ),
    )
