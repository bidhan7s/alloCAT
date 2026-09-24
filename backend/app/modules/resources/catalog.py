from dataclasses import dataclass
from datetime import datetime
from math import ceil


ACTIVE_STATUS = "active"


@dataclass(frozen=True)
class CatalogResource:
    id: str
    name: str
    category: str
    capacity: int | None
    features: tuple[str, ...]
    location: str
    status: str = ACTIVE_STATUS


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


RESOURCE_CATALOG: tuple[CatalogResource, ...] = (
    CatalogResource(
        id="res_001",
        name="Group Study Room 202",
        category="study_room",
        capacity=6,
        features=("whiteboard", "projector", "wheelchair_accessible", "quiet"),
        location="Demo Campus Library, Floor 2",
    ),
    CatalogResource(
        id="res_002",
        name="Group Study Room 203",
        category="study_room",
        capacity=4,
        features=("whiteboard", "quiet"),
        location="Demo Campus Library, Floor 2",
    ),
    CatalogResource(
        id="res_003",
        name="Large Meeting Room 110",
        category="meeting_room",
        capacity=12,
        features=("projector", "video_conferencing", "hdmi", "wheelchair_accessible"),
        location="Student Center, Floor 1",
    ),
    CatalogResource(
        id="res_004",
        name="Music Practice Room 3",
        category="music_room",
        capacity=2,
        features=("piano", "soundproof", "quiet"),
        location="Fine Arts Building, Floor 1",
    ),
    CatalogResource(
        id="res_005",
        name="Laptop Cart Laptop 01",
        category="laptop",
        capacity=None,
        features=("hdmi", "usb_c", "webcam"),
        location="Library Equipment Desk",
    ),
    CatalogResource(
        id="res_006",
        name="Canon Camera Kit 01",
        category="camera",
        capacity=None,
        features=("tripod", "sd_card", "carrying_case"),
        location="Media Lab Equipment Desk",
    ),
    CatalogResource(
        id="res_007",
        name="VR Headset Kit 01",
        category="vr_equipment",
        capacity=None,
        features=("controllers", "carrying_case", "usb_c"),
        location="Innovation Lab",
    ),
    CatalogResource(
        id="res_008",
        name="Study Room Maintenance Placeholder",
        category="study_room",
        capacity=8,
        features=("whiteboard", "projector"),
        location="Demo Campus Library, Floor 3",
        status="maintenance",
    ),
)

KNOWN_CATEGORIES = frozenset(resource.category for resource in RESOURCE_CATALOG)
KNOWN_FEATURES = frozenset(feature for resource in RESOURCE_CATALOG for feature in resource.features)


def filter_resources(
    filters: ResourceFilters,
    *,
    page: int,
    page_size: int,
    resources: tuple[CatalogResource, ...] = RESOURCE_CATALOG,
) -> tuple[list[ResourceResult], Pagination]:
    results = [
        ResourceResult(resource=resource, is_available=_availability_for(resource, filters))
        for resource in resources
        if _matches_resource(resource, filters)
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


def _availability_for(resource: CatalogResource, filters: ResourceFilters) -> bool | None:
    if not filters.has_time_range:
        return None

    # Placeholder until the reservation module lands. The catalog already filters out
    # non-active resources; SCRUM reservation work should replace this with overlap checks.
    return resource.status == ACTIVE_STATUS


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
