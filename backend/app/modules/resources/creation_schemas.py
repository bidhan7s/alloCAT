"""Creation contract aligned with the resource database constraints."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
DisplayText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ResourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: DisplayText
    kind: Literal["ROOM", "EQUIPMENT"]
    category: ShortText
    location: DisplayText
    equipment_type: ShortText | None = Field(default=None, alias="equipmentType")
    capacity: Annotated[int, Field(strict=True, ge=1, le=2147483647)] | None = None
    features: list[str] = Field(default_factory=list)
    status: Literal["ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED"] = "ACTIVE"

    @field_validator("name", "category", "location", "equipment_type")
    @classmethod
    def reject_null_character(cls, value: str | None) -> str | None:
        if value is not None and "\x00" in value:
            raise ValueError("text must not contain null characters")
        return value

    @field_validator("features")
    @classmethod
    def normalize_features(cls, values: list[str]) -> list[str]:
        normalized = [value.strip().lower() for value in values]
        if any(not value for value in normalized):
            raise ValueError("features must contain nonempty names")
        if any("\x00" in value for value in normalized):
            raise ValueError("features must not contain null characters")
        return list(dict.fromkeys(normalized))

    @model_validator(mode="after")
    def validate_kind_fields(self) -> Self:
        if self.kind == "ROOM":
            if self.capacity is None or self.equipment_type is not None:
                raise ValueError("rooms require capacity and must not have equipmentType")
        elif self.capacity is not None or self.equipment_type is None:
            raise ValueError("equipment requires equipmentType and must not have capacity")
        return self


class ResourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    name: str
    kind: str
    category: str
    location: str
    equipment_type: str | None = Field(alias="equipmentType")
    capacity: int | None
    features: list[str]
    status: str
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")

    @field_validator("id", mode="before")
    @classmethod
    def stringify_id(cls, value: int | str) -> str:
        return str(value)
