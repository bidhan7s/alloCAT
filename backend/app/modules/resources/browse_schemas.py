"""SCRUM-58: creation-compatible list/detail responses with string bigint IDs."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.resources.creation_schemas import ResourceResponse


class ResourceListItem(ResourceResponse):
    is_available: bool | None = Field(default=None, alias="isAvailable")
    next_available_time: datetime | None = Field(default=None, alias="nextAvailableTime")


class AppliedFilters(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    category: str | None
    min_capacity: int | None = Field(alias="minCapacity")
    features: list[str]
    equipment_type: str | None = Field(alias="equipmentType")
    start_time: datetime | None = Field(alias="startTime")
    end_time: datetime | None = Field(alias="endTime")
    available_only: bool | None = Field(alias="availableOnly")


class PaginationResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    page: int
    page_size: int = Field(alias="pageSize")
    total_items: int = Field(alias="totalItems")
    total_pages: int = Field(alias="totalPages")


class ResourceListResponse(BaseModel):
    items: list[ResourceListItem]
    filters: AppliedFilters
    pagination: PaginationResponse
