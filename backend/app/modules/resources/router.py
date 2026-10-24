from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.modules.auth.dependencies import CurrentUser, bearer_scheme
from app.modules.auth.errors import auth_error
from app.modules.resources.availability_client import (
    fetch_unavailable_resource_ids, get_reservation_client,
)
from app.modules.resources.catalog import (
    ResourceFilters,
    filter_resources,
    known_categories,
    known_features,
    load_catalog_resources,
    matching_resources,
    unavailable_resource_ids,
)


class NoStoreRoute(APIRoute):
    """Keep existing error bodies while preventing cached availability responses."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def no_store(request: Request) -> Response:
            try:
                response = await handler(request)
            except HTTPException as exc:
                exc.headers = {**(exc.headers or {}), "Cache-Control": "no-store"}
                raise
            except RequestValidationError as exc:
                response = await request_validation_exception_handler(request, exc)
            response.headers["Cache-Control"] = "no-store"
            return response

        return no_store


router = APIRouter(prefix="/api/v1/resources", tags=["resources"], route_class=NoStoreRoute)

MIN_RESERVATION_DURATION = timedelta(minutes=15)
SLOT_MINUTES = 15


@router.get("/availability")
def list_resource_availability(
    _user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    reservation_client: Annotated[httpx.Client, Depends(get_reservation_client)],
    category: Annotated[str | None, Query(min_length=1)] = None,
    min_capacity: Annotated[int | None, Query(alias="minCapacity", ge=1)] = None,
    features: Annotated[str | None, Query(min_length=1)] = None,
    start_time: Annotated[datetime | None, Query(alias="startTime")] = None,
    end_time: Annotated[datetime | None, Query(alias="endTime")] = None,
    available_only: Annotated[bool | None, Query(alias="availableOnly")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> dict[str, object]:
    normalized_available_only = _normalize_time_range(
        start_time=start_time,
        end_time=end_time,
        available_only=available_only,
    )
    resources = load_catalog_resources(db)
    normalized_category = _normalize_category(category, known_categories(resources))
    normalized_features = _normalize_features(features, known_features(resources))

    filters = ResourceFilters(
        category=normalized_category,
        min_capacity=min_capacity,
        features=tuple(normalized_features),
        start_time=start_time,
        end_time=end_time,
        available_only=normalized_available_only,
    )
    candidates = matching_resources(filters, resources)
    unavailable_ids = frozenset()
    if filters.has_time_range and candidates:
        if settings.catalog_availability_source == "reservation_service":
            if credentials is None:
                raise auth_error(401, "AUTHENTICATION_REQUIRED", "Please sign in to continue.")
            blocked = fetch_unavailable_resource_ids(
                [int(resource.id) for resource in candidates],
                start_time=start_time, end_time=end_time, token=credentials.credentials,
                client=reservation_client, settings=settings,
            )
            unavailable_ids = frozenset(str(resource_id) for resource_id in blocked)
        else:
            # Transitional source selection, never a fallback after an API failure.
            unavailable_ids = unavailable_resource_ids(
                db, start_time=start_time, end_time=end_time,
            )
    items, pagination = filter_resources(
        filters,
        page=page,
        page_size=page_size,
        resources=candidates,
        unavailable_ids=unavailable_ids,
    )

    return {
        "items": [
            {
                "id": item.resource.id,
                "name": item.resource.name,
                "category": item.resource.category,
                "capacity": item.resource.capacity,
                "features": list(item.resource.features),
                "location": item.resource.location,
                "status": item.resource.status,
                "isAvailable": item.is_available,
                "nextAvailableTime": _datetime_to_json(item.next_available_time),
            }
            for item in items
        ],
        "filters": {
            "category": normalized_category,
            "minCapacity": min_capacity,
            "features": normalized_features,
            "startTime": _datetime_to_json(start_time),
            "endTime": _datetime_to_json(end_time),
            "availableOnly": normalized_available_only,
        },
        "pagination": {
            "page": pagination.page,
            "pageSize": pagination.page_size,
            "totalItems": pagination.total_items,
            "totalPages": pagination.total_pages,
        },
    }


def _normalize_category(
    category: str | None, valid_categories: frozenset[str]
) -> str | None:
    if category is None:
        return None
    if not category.strip():
        raise HTTPException(status_code=422, detail="category must not be empty")
    if category not in valid_categories:
        raise HTTPException(status_code=422, detail=f"Unknown resource category: {category}")
    return category


def _normalize_features(features: str | None, valid_features: frozenset[str]) -> list[str]:
    if features is None:
        return []

    normalized_features: list[str] = []
    seen: set[str] = set()
    for raw_feature in features.split(","):
        feature = raw_feature.strip()
        if not feature:
            raise HTTPException(status_code=422, detail="features must not contain empty values")
        if feature not in valid_features:
            raise HTTPException(status_code=422, detail=f"Unknown resource feature: {feature}")
        if feature not in seen:
            seen.add(feature)
            normalized_features.append(feature)
    return normalized_features


def _normalize_time_range(
    *,
    start_time: datetime | None,
    end_time: datetime | None,
    available_only: bool | None,
) -> bool | None:
    if start_time is None and end_time is None:
        return None
    if start_time is None or end_time is None:
        raise HTTPException(
            status_code=422,
            detail="startTime and endTime must both be provided for availability filtering",
        )
    if start_time.utcoffset() is None or end_time.utcoffset() is None:
        raise HTTPException(
            status_code=422,
            detail="startTime and endTime must include a timezone",
        )
    if start_time >= end_time:
        raise HTTPException(status_code=422, detail="startTime must be before endTime")
    now = datetime.now(UTC)
    if start_time.astimezone(UTC) < now:
        raise HTTPException(status_code=422, detail="startTime must not be in the past")
    duration = end_time - start_time
    if duration < MIN_RESERVATION_DURATION:
        raise HTTPException(
            status_code=422,
            detail="reservation duration must be at least 15 minutes",
        )
    if duration > timedelta(minutes=settings.reservation_max_duration_minutes):
        raise HTTPException(
            status_code=422,
            detail=(
                "reservation duration must not exceed "
                f"{settings.reservation_max_duration_minutes} minutes"
            ),
        )
    if start_time.astimezone(UTC) > now + timedelta(days=settings.reservation_advance_days):
        raise HTTPException(
            status_code=422,
            detail=f"startTime must be within {settings.reservation_advance_days} days",
        )
    if not _on_slot_boundary(start_time) or not _on_slot_boundary(end_time):
        raise HTTPException(
            status_code=422,
            detail="startTime and endTime must align to 15-minute increments",
        )

    return True if available_only is None else available_only


def _on_slot_boundary(value: datetime) -> bool:
    return value.minute % SLOT_MINUTES == 0 and value.second == 0 and value.microsecond == 0


def _datetime_to_json(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None
