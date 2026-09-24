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
    ForeignKeyConstraint,
    Identity,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:  # avoid runtime circular import; resolved from the registry
    from app.models.reservation import Reservation


class ResourceAllocation(Base):
    __tablename__ = "resource_allocations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("resources.id", ondelete="RESTRICT")
    )
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reservation_id: Mapped[int | None] = mapped_column(
        BigInteger, unique=True
    )
    # The FK is added by the Sprint-2 migration that creates offers.
    offer_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    reservation: Mapped["Reservation | None"] = relationship(
        back_populates="allocation"
    )

    __table_args__ = (
        ExcludeConstraint(
            ("resource_id", "="),
            (text("tstzrange(start_time, end_time, '[)')"), "&&"),
            where=text("released_at IS NULL"), using="gist",
            name="ex_resource_allocations_no_overlap",
        ),
        ForeignKeyConstraint(
            ["reservation_id", "resource_id", "start_time", "end_time"],
            ["reservations.id", "reservations.resource_id",
             "reservations.start_time", "reservations.end_time"],
            name="fk_resource_allocations_reservation", ondelete="RESTRICT",
        ),
        CheckConstraint("end_time > start_time", name="ck_resource_allocations_time_order"),
        CheckConstraint("isfinite(start_time) AND isfinite(end_time)",
                        name="ck_resource_allocations_finite_times"),
        CheckConstraint(
            "num_nonnulls(reservation_id, offer_id) = 1",
            name="ck_resource_allocations_one_owner",
        ),
    )
