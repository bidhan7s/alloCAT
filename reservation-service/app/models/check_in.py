"""Successful room check-ins owned by the Reservation service."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.reservation import Reservation


class CheckIn(Base):
    __tablename__ = "check_ins"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    reservation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    reservation: Mapped[Reservation] = relationship(back_populates="check_in")

    __table_args__ = (
        ForeignKeyConstraint(
            ["reservation_id"],
            ["reservations.id"],
            name="fk_check_ins_reservation",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("reservation_id", name="uq_check_ins_reservation_id"),
        CheckConstraint("method = 'QR'", name="ck_check_ins_method"),
    )
