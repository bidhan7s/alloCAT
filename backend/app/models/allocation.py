"""Resource-allocation model — the capacity claim the database protects.

released_at NULL means the (start_time, end_time) interval is blocked for
resource_id; migration 0002's ex_resource_allocations_no_overlap constraint
rejects any overlapping unreleased row for the same resource. Reservations
today, offers from Sprint 2, both claim capacity through this table.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:  # avoid runtime circular import; resolved from the registry
    from app.models.reservation import Reservation


class ResourceAllocation(Base):
    __tablename__ = "resource_allocations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("resources.id", ondelete="RESTRICT")
    )
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reservation_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("reservations.id", ondelete="RESTRICT"), unique=True
    )
    # FK + unique added by the Sprint-2 migration that creates offers.
    offer_id: Mapped[int | None] = mapped_column(BigInteger)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    reservation: Mapped["Reservation | None"] = relationship(
        back_populates="allocation"
    )

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="ck_resource_allocations_time_order"),
        CheckConstraint(
            "num_nonnulls(reservation_id, offer_id) = 1",
            name="ck_resource_allocations_one_owner",
        ),
    )
