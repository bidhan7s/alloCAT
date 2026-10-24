"""Filter, sort, count and paginate resources using the selected availability source."""

from collections.abc import Mapping

from sqlalchemy import func, literal, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.models import Resource
from app.models.allocation import ResourceAllocation
from app.modules.resources.catalog import ResourceFilters


def category_values(db: Session) -> frozenset[str]:
    return frozenset(db.scalars(select(Resource.category).distinct()))


def feature_values(db: Session) -> frozenset[str]:
    return frozenset(db.scalars(select(func.unnest(Resource.features)).distinct()))


def resource_by_id(db: Session, resource_id: int) -> Resource | None:
    return db.get(Resource, resource_id)


def _resource_conditions(
    filters: ResourceFilters, *, equipment_type: str | None,
) -> list[ColumnElement[bool]]:
    conditions = [Resource.status == "ACTIVE"]
    if filters.category is not None:
        conditions.append(Resource.category == filters.category)
    if filters.min_capacity is not None:
        conditions.append(Resource.capacity >= filters.min_capacity)
    if filters.features:
        conditions.append(Resource.features.contains(list(filters.features)))
    if equipment_type is not None:
        conditions.append(Resource.equipment_type == equipment_type)
    return conditions


def resource_candidate_ids(
    db: Session, filters: ResourceFilters, *, equipment_type: str | None,
) -> list[int]:
    """Read all matching IDs before availability filtering or pagination."""
    return list(db.scalars(
        select(Resource.id).where(*_resource_conditions(filters, equipment_type=equipment_type))
        .order_by(Resource.id)
    ))


def resource_page(
    db: Session, filters: ResourceFilters, *, equipment_type: str | None,
    page: int, page_size: int, availability: Mapping[int, bool] | None = None,
) -> tuple[list[tuple[Resource, bool | None]], int]:
    conditions = _resource_conditions(filters, equipment_type=equipment_type)

    available = literal(None)
    if filters.has_time_range:
        if availability is None:
            available = ~select(ResourceAllocation.id).where(
                ResourceAllocation.resource_id == Resource.id,
                ResourceAllocation.released_at.is_(None),
                ResourceAllocation.start_time < filters.end_time,
                ResourceAllocation.end_time > filters.start_time,
            ).exists()
        else:
            if not availability:
                return [], 0
            # Do not assume that resources added/activated since the lookup are free.
            conditions.append(Resource.id.in_(list(availability)))
            available = Resource.id.not_in([
                resource_id for resource_id, is_available in availability.items() if not is_available
            ])
        if filters.available_only:
            conditions.append(available)

    total = db.scalar(select(func.count()).select_from(Resource).where(*conditions)) or 0
    ordering = [Resource.category, Resource.capacity.asc().nulls_last(), Resource.name, Resource.id]
    if filters.has_time_range:
        ordering.insert(0, available.desc())
    rows = db.execute(
        select(Resource, available).where(*conditions).order_by(*ordering)
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [(resource, is_available) for resource, is_available in rows], total
