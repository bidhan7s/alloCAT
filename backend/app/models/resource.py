"""Resource inventory contract from the local docs/database-schema.md."""

from datetime import datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, FetchedValue, Identity, Index,
    Integer, String, Text, func, text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Resource(Base):
    __tablename__ = "resources"
    __table_args__ = (
        CheckConstraint("btrim(name) <> ''", name="ck_resources_name_nonempty"),
        CheckConstraint("btrim(category) <> ''", name="ck_resources_category_nonempty"),
        CheckConstraint("btrim(location) <> ''", name="ck_resources_location_nonempty"),
        CheckConstraint("kind IN ('ROOM', 'EQUIPMENT')", name="ck_resources_kind"),
        CheckConstraint(
            "(kind = 'ROOM' AND capacity IS NOT NULL AND capacity > 0) OR "
            "(kind = 'EQUIPMENT' AND capacity IS NULL)", name="ck_resources_capacity",
        ),
        CheckConstraint(
            "(kind = 'ROOM' AND equipment_type IS NULL) OR "
            "(kind = 'EQUIPMENT' AND equipment_type IS NOT NULL "
            "AND btrim(equipment_type) <> '')", name="ck_resources_equipment_type",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'DISABLED', 'MAINTENANCE', 'RETIRED')",
            name="ck_resources_status",
        ),
        CheckConstraint("resource_features_valid(features)", name="ck_resources_features"),
        Index("ix_resources_category_status", "category", "status"),
        Index("ix_resources_equipment_type_status", "equipment_type", "status"),
        Index("ix_resources_room_capacity", "capacity", postgresql_where=text("kind = 'ROOM'")),
        Index("ix_resources_features", "features", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(40))
    equipment_type: Mapped[str | None] = mapped_column(String(40))
    location: Mapped[str] = mapped_column(String(120))
    capacity: Mapped[int | None] = mapped_column(Integer)
    features: Mapped[list[str]] = mapped_column(
        MutableList.as_mutable(ARRAY(Text)), server_default=text("'{}'::text[]")
    )
    status: Mapped[str] = mapped_column(String(20), server_default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )
