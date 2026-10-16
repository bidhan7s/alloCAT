"""Resource time-slot claims owned by the Reservation service."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Identity,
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
    # Preserve the existing column even though offers are outside this task.
    offer_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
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
            "num_nonnulls(reservation_id, offer_id) = 1",
            name="ck_resource_allocations_one_owner",
        ),
    )
