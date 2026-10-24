from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from math import ceil

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Resource


ACTIVE_STATUS = "active"


@dataclass(frozen=True)
class CatalogResource:
    id: str
    name: str
    category: str
    capacity: int | None
    features: tuple[str, ...]
    location: str
    status: str


@dataclass(frozen=True)
class ResourceFilters:
    category: str | None = None
    min_capacity: int | None = None
    features: tuple[str, ...] = ()
    start_time: datetime | None = None
    end_time: datetime | None = None
    available_only: bool | None = None

    @property
    def has_time_range(self) -> bool:
        return self.start_time is not None and self.end_time is not None


@dataclass(frozen=True)
class Pagination:
    page: int
    page_size: int
    total_items: int
    total_pages: int


@dataclass(frozen=True)
class ResourceResult:
    resource: CatalogResource
    is_available: bool | None
    next_available_time: datetime | None = None


def load_catalog_resources(db: Session) -> tuple[CatalogResource, ...]:
    resources = db.scalars(select(Resource).order_by(Resource.id)).all()
    return tuple(
        CatalogResource(
            id=str(resource.id),
            name=resource.name,
            category=resource.category,
            capacity=resource.capacity,
            features=tuple(resource.features),
            location=resource.location,
            status=resource.status.lower(),
        )
        for resource in resources
    )


def known_categories(resources: Sequence[CatalogResource]) -> frozenset[str]:
    return frozenset(resource.category for resource in resources)


def known_features(resources: Sequence[CatalogResource]) -> frozenset[str]:
    return frozenset(feature for resource in resources for feature in resource.features)


def unavailable_resource_ids(
    db: Session, *, start_time: datetime, end_time: datetime
) -> frozenset[str]:
    """Return resources claimed by an unreleased overlapping allocation.

    The strict comparisons implement half-open intervals: an allocation ending
    at the requested start, or starting at the requested end, remains adjacent
    and does not block the request.
    """
    resource_ids = db.execute(
        text(
            "SELECT DISTINCT resource_id FROM resource_allocations "
            "WHERE released_at IS NULL "
            "AND start_time < :requested_end "
            "AND end_time > :requested_start"
        ),
        {"requested_start": start_time, "requested_end": end_time},
    ).scalars()
    return frozenset(str(resource_id) for resource_id in resource_ids)


def filter_resources(
    filters: ResourceFilters,
    *,
    page: int,
    page_size: int,
    resources: Sequence[CatalogResource],
    unavailable_ids: frozenset[str] = frozenset(),
) -> tuple[list[ResourceResult], Pagination]:
    results = [
        ResourceResult(
            resource=resource,
            is_available=_availability_for(resource, filters, unavailable_ids),
        )
        for resource in matching_resources(filters, resources)
    ]
    results.sort(key=_sort_key)

    if filters.has_time_range and filters.available_only is True:
        results = [result for result in results if result.is_available is True]

    total_items = len(results)
    total_pages = ceil(total_items / page_size) if total_items else 0
    start_index = (page - 1) * page_size
    end_index = start_index + page_size

    return results[start_index:end_index], Pagination(
        page=page,
        page_size=page_size,
        total_items=total_items,
        total_pages=total_pages,
    )


def matching_resources(
    filters: ResourceFilters, resources: Sequence[CatalogResource],
) -> list[CatalogResource]:
    """Select catalog candidates before requesting availability or taking a page."""
    return [resource for resource in resources if _matches_resource(resource, filters)]


def _matches_resource(resource: CatalogResource, filters: ResourceFilters) -> bool:
    if resource.status != ACTIVE_STATUS:
        return False
    if filters.category is not None and resource.category != filters.category:
        return False
    if filters.min_capacity is not None:
        if resource.capacity is None or resource.capacity < filters.min_capacity:
            return False
    if filters.features and not set(filters.features).issubset(resource.features):
        return False
    return True


def _availability_for(
    resource: CatalogResource,
    filters: ResourceFilters,
    unavailable_ids: frozenset[str],
) -> bool | None:
    if not filters.has_time_range:
        return None
    return resource.id not in unavailable_ids


def _sort_key(result: ResourceResult) -> tuple[int, str, int, int, str, str]:
    resource = result.resource
    capacity_is_null = 1 if resource.capacity is None else 0
    capacity_value = resource.capacity if resource.capacity is not None else 0
    unavailable_rank = 0 if result.is_available is not False else 1
    return (
        unavailable_rank,
        resource.category,
        capacity_is_null,
        capacity_value,
        resource.name,
        resource.id,
    )
