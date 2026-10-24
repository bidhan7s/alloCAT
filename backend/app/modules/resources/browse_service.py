"""SCRUM-58 reads reuse existing availability validation without changing it.

List/detail expose uppercase inventory states, matching resource creation.
The existing /availability endpoint keeps its lowercase response contract.
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.resources import browse_repository
from app.modules.resources.browse_schemas import (
    AppliedFilters, PaginationResponse, ResourceListItem, ResourceListResponse,
)
from app.modules.resources.catalog import ResourceFilters
from app.modules.resources.creation_schemas import ResourceResponse
from app.modules.resources.router import (
    _normalize_category, _normalize_features, _normalize_time_range,
)


def list_resources(
    db: Session, *, category: str | None, min_capacity: int | None, features: str | None,
    equipment_type: str | None, start_time: datetime | None, end_time: datetime | None,
    available_only: bool | None, page: int, page_size: int,
    get_unavailable: Callable[[list[int]], frozenset[int]] | None = None,
) -> ResourceListResponse:
    available_only = _normalize_time_range(
        start_time=start_time, end_time=end_time, available_only=available_only,
    )
    category = _normalize_category(
        category, browse_repository.category_values(db) if category is not None else frozenset(),
    )
    normalized_features = _normalize_features(
        features, browse_repository.feature_values(db) if features is not None else frozenset(),
    )
    if equipment_type is not None and (
        not equipment_type.strip() or "\x00" in equipment_type
    ):
        raise HTTPException(status_code=422, detail="equipmentType must be nonempty valid text")
    filters = ResourceFilters(
        category=category, min_capacity=min_capacity, features=tuple(normalized_features),
        start_time=start_time, end_time=end_time, available_only=available_only,
    )
    availability = None
    if get_unavailable is not None and filters.has_time_range:
        candidate_ids = browse_repository.resource_candidate_ids(
            db, filters, equipment_type=equipment_type,
        )
        blocked = get_unavailable(candidate_ids) if candidate_ids else frozenset()
        availability = {resource_id: resource_id not in blocked for resource_id in candidate_ids}
    rows, total = browse_repository.resource_page(
        db, filters, equipment_type=equipment_type, page=page, page_size=page_size,
        availability=availability,
    )
    return ResourceListResponse(
        items=[ResourceListItem.model_validate(resource).model_copy(
            update={"is_available": is_available},
        ) for resource, is_available in rows],
        filters=AppliedFilters(
            category=category, min_capacity=min_capacity, features=normalized_features,
            equipment_type=equipment_type, start_time=start_time, end_time=end_time,
            available_only=available_only,
        ),
        pagination=PaginationResponse(
            page=page, page_size=page_size, total_items=total,
            total_pages=(total + page_size - 1) // page_size,
        ),
    )


def get_resource(db: Session, resource_id: int) -> ResourceResponse:
    resource = browse_repository.resource_by_id(db, resource_id)
    if resource is None:
        raise HTTPException(status_code=404, detail={
            "code": "RESOURCE_NOT_FOUND", "message": "Resource not found.", "fieldErrors": [],
        })
    return ResourceResponse.model_validate(resource)
