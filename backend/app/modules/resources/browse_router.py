"""SCRUM-58 router, registered after existing static resource routes."""

from datetime import datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Path, Query, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.modules.auth.dependencies import CurrentUser, bearer_scheme
from app.modules.auth.errors import auth_error
from app.modules.resources import browse_service
from app.modules.resources.availability_client import (
    fetch_unavailable_resource_ids, get_reservation_client,
)
from app.modules.resources.browse_schemas import ResourceListResponse
from app.modules.resources.creation_schemas import ResourceResponse
from app.modules.resources.router import NoStoreRoute


router = APIRouter(prefix="/api/v1/resources", tags=["resources"], route_class=NoStoreRoute)


@router.get("", response_model=ResourceListResponse)
def list_resources(
    _user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
    response: Response,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    reservation_client: Annotated[httpx.Client, Depends(get_reservation_client)],
    category: Annotated[str | None, Query(min_length=1)] = None,
    min_capacity: Annotated[int | None, Query(alias="minCapacity", ge=1)] = None,
    features: Annotated[str | None, Query(min_length=1)] = None,
    equipment_type: Annotated[
        str | None, Query(alias="equipmentType", min_length=1, max_length=40)
    ] = None,
    start_time: Annotated[datetime | None, Query(alias="startTime")] = None,
    end_time: Annotated[datetime | None, Query(alias="endTime")] = None,
    available_only: Annotated[bool | None, Query(alias="availableOnly")] = None,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> ResourceListResponse:
    response.headers["Cache-Control"] = "no-store"

    def get_unavailable(resource_ids: list[int]) -> frozenset[int]:
        if credentials is None:
            raise auth_error(401, "AUTHENTICATION_REQUIRED", "Please sign in to continue.")
        return fetch_unavailable_resource_ids(
            resource_ids, start_time=start_time, end_time=end_time,
            token=credentials.credentials, client=reservation_client, settings=settings,
        )

    return browse_service.list_resources(
        db, category=category, min_capacity=min_capacity, features=features,
        equipment_type=equipment_type, start_time=start_time, end_time=end_time,
        available_only=available_only, page=page, page_size=page_size,
        get_unavailable=(
            get_unavailable if settings.catalog_availability_source == "reservation_service" else None
        ),
    )


@router.get("/{resource_id}", response_model=ResourceResponse)
def get_resource(
    _user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
    resource_id: Annotated[int, Path(ge=1, le=9223372036854775807)],
    response: Response,
) -> ResourceResponse:
    response.headers["Cache-Control"] = "no-store"
    return browse_service.get_resource(db, resource_id)
