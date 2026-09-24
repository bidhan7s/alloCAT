"""Resource catalog tables from the SCRUM-55 schema design."""

from datetime import datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, Column, DateTime, FetchedValue, ForeignKey,
    ForeignKeyConstraint, Identity, Index, Integer, String, Table, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class CatalogTimestamps:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )


resource_features = Table(
    "resource_features", Base.metadata,
    Column("resource_id", BigInteger, ForeignKey("resources.id", ondelete="CASCADE"),
           primary_key=True),
    Column("feature_id", BigInteger, ForeignKey("features.id", ondelete="CASCADE"),
           primary_key=True),
    Index("ix_resource_features_feature_resource", "feature_id", "resource_id"),
)


class Category(CatalogTimestamps, Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_categories_slug"),
        UniqueConstraint("id", "kind", name="uq_categories_id_kind"),
        CheckConstraint("kind IN ('room', 'equipment')", name="ck_categories_kind"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20))
    resources: Mapped[list["Resource"]] = relationship(
        back_populates="category", passive_deletes="all"
    )


class Resource(CatalogTimestamps, Base):
    __tablename__ = "resources"
    __table_args__ = (
        UniqueConstraint("code", name="uq_resources_code"),
        ForeignKeyConstraint(
            ["category_id", "kind"], ["categories.id", "categories.kind"],
            name="fk_resources_category_kind", ondelete="RESTRICT",
        ),
        CheckConstraint("kind IN ('room', 'equipment')", name="ck_resources_kind"),
        CheckConstraint(
            "(kind = 'room' AND capacity IS NOT NULL AND capacity > 0) OR "
            "(kind = 'equipment' AND capacity IS NULL)", name="ck_resources_capacity",
        ),
        CheckConstraint(
            "operational_status IN ('operational', 'maintenance', 'out_of_service')",
            name="ck_resources_operational_status",
        ),
        Index("ix_resources_category_status", "category_id", "operational_status"),
        Index("ix_resources_name_id", "name", "id"),
        Index("ix_resources_room_capacity", "capacity", postgresql_where=text("kind = 'room'")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(String(30))
    category_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str] = mapped_column(String(200))
    capacity: Mapped[int | None] = mapped_column(Integer)
    operational_status: Mapped[str] = mapped_column(String(30), server_default="operational")
    category: Mapped[Category] = relationship(back_populates="resources")
    features: Mapped[list["Feature"]] = relationship(
        secondary=resource_features, back_populates="resources", passive_deletes=True
    )


class Feature(CatalogTimestamps, Base):
    __tablename__ = "features"
    __table_args__ = (UniqueConstraint("slug", name="uq_features_slug"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(100))
    resources: Mapped[list[Resource]] = relationship(
        secondary=resource_features, back_populates="features", passive_deletes=True
    )
