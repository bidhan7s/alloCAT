"""Stored results for Waitlist selection and acknowledgment retries."""

from datetime import datetime
from typing import TypeAlias
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    SmallInteger,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

JsonValue: TypeAlias = (
    str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
)


class WaitlistOperation(Base):
    __tablename__ = "waitlist_operations"

    operation_type: Mapped[str] = mapped_column(String(16), primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    request_payload: Mapped[dict[str, JsonValue]] = mapped_column(JSONB, nullable=False)
    response_payload: Mapped[dict[str, JsonValue]] = mapped_column(JSONB, nullable=False)
    http_status: Mapped[int] = mapped_column(SmallInteger)
    # Keep historical IDs without foreign keys; offers live in Reservation.
    entry_id: Mapped[int | None] = mapped_column(BigInteger)
    offer_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "operation_type IN ('SELECT', 'ACKNOWLEDGE')",
            name="ck_waitlist_operations_type",
        ),
        CheckConstraint("http_status IN (200, 409)", name="ck_waitlist_operations_http_status"),
        CheckConstraint(
            "jsonb_typeof(request_payload) = 'object'",
            name="ck_waitlist_operations_request_object",
        ),
        CheckConstraint(
            "jsonb_typeof(response_payload) = 'object'",
            name="ck_waitlist_operations_response_object",
        ),
        CheckConstraint("entry_id > 0", name="ck_waitlist_operations_entry_id"),
        CheckConstraint("offer_id > 0", name="ck_waitlist_operations_offer_id"),
        CheckConstraint(
            "operation_type != 'SELECT' OR offer_id IS NULL",
            name="ck_waitlist_operations_selection_offer",
        ),
        CheckConstraint(
            "operation_type != 'ACKNOWLEDGE' OR http_status != 200 "
            "OR (entry_id IS NOT NULL AND offer_id IS NOT NULL)",
            name="ck_waitlist_operations_acknowledgment_ids",
        ),
        Index(
            "uq_waitlist_operations_acknowledged_entry",
            "entry_id",
            unique=True,
            postgresql_where=text("operation_type = 'ACKNOWLEDGE' AND http_status = 200"),
        ),
        Index(
            "uq_waitlist_operations_acknowledged_offer",
            "offer_id",
            unique=True,
            postgresql_where=text("operation_type = 'ACKNOWLEDGE' AND http_status = 200"),
        ),
    )
