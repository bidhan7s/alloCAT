"""Validate batch availability requests and describe their public responses."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, StrictInt,
    ValidationInfo, field_validator,
)
from pydantic.alias_generators import to_camel

from app.modules.reservations.schemas import MAX_RESOURCE_ID, IsoDateTime


class AvailabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_ids: list[Annotated[StrictInt, Field(gt=0, le=MAX_RESOURCE_ID)]] = Field(
        alias="resourceIds", min_length=1, max_length=500,
    )
    start_time: IsoDateTime = Field(alias="startTime")
    end_time: IsoDateTime = Field(alias="endTime")

    @field_validator("resource_ids")
    @classmethod
    def unique_ids(cls, value: list[int]) -> list[int]:
        # Field limits run first, so duplicates cannot bypass the batch limit.
        return list(dict.fromkeys(value))

    @field_validator("start_time", "end_time")
    @classmethod
    def utc_timestamp(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("must include a UTC offset")
        try:
            return value.astimezone(UTC)
        except OverflowError:
            raise ValueError("must be representable in UTC") from None

    @field_validator("end_time")
    @classmethod
    def ordered_interval(cls, value: datetime, info: ValidationInfo) -> datetime:
        start = info.data.get("start_time")
        if start is not None and value <= start:
            raise ValueError("must be after startTime")
        return value


class AvailabilityItem(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    resource_id: str
    is_available: StrictBool


class AvailabilityResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    start_time: AwareDatetime
    end_time: AwareDatetime
    items: list[AvailabilityItem]
