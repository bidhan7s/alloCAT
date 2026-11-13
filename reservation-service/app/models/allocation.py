"""Resource time-slot claims owned by the Reservation service."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:
    from app.models.reservation import Reservation


class ResourceAllocation(Base):
    __tablename__ = "resource_allocations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # Resources are owned by the backend, so there is no cross-service foreign key.
    resource_id: Mapped[int] = mapped_column(BigInteger)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reservation_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    offer_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    queue_operation_id: Mapped[int | None] = mapped_column(BigInteger)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    reservation: Mapped["Reservation | None"] = relationship(back_populates="allocation")

    __table_args__ = (
        ExcludeConstraint(
            ("resource_id", "="),
            (text("tstzrange(start_time, end_time, '[)')"), "&&"),
            where=text("released_at IS NULL"),
            using="gist",
            name="ex_resource_allocations_no_overlap",
        ),
        ForeignKeyConstraint(
            ["offer_id", "resource_id", "start_time", "end_time"],
            ["offers.id", "offers.resource_id", "offers.start_time", "offers.end_time"],
            name="fk_resource_allocations_offer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["queue_operation_id", "resource_id", "start_time", "end_time"],
            ["queue_processing_operations.id", "queue_processing_operations.resource_id",
             "queue_processing_operations.protected_start", "queue_processing_operations.protected_end"],
            name="fk_resource_allocations_queue_operation",
            ondelete="RESTRICT",
        ),
        Index(
            "uq_resource_allocations_live_operation", "queue_operation_id", unique=True,
            postgresql_where=text("released_at IS NULL AND queue_operation_id IS NOT NULL"),
        ),
        ForeignKeyConstraint(
            ["reservation_id", "resource_id", "start_time", "end_time"],
            [
                "reservations.id", "reservations.resource_id",
                "reservations.start_time", "reservations.end_time",
            ],
            name="fk_resource_allocations_reservation",
            ondelete="RESTRICT",
        ),
        CheckConstraint("end_time > start_time", name="ck_resource_allocations_time_order"),
        CheckConstraint(
            "isfinite(start_time) AND isfinite(end_time)",
            name="ck_resource_allocations_finite_times",
        ),
        CheckConstraint(
            "num_nonnulls(reservation_id, offer_id, queue_operation_id) = 1",
            name="ck_resource_allocations_one_owner",
        ),
    )
