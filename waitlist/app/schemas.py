"""Public waitlist contract; identities are never supplied by the caller."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, model_validator,
)
from pydantic.alias_generators import to_camel

MAX_ID = 9223372036854775807


def parse_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Use an ISO 8601 timestamp string with a UTC offset.")
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("Times must include a UTC offset.")
    try:
        return moment.astimezone(UTC)
    except OverflowError as exc:
        raise ValueError("Timestamp must be representable in UTC.") from exc


class WaitlistJoin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_id: StrictInt = Field(alias="resourceId", gt=0, le=MAX_ID)
    desired_start: Annotated[AwareDatetime, BeforeValidator(parse_time)] = Field(alias="desiredStart")
    desired_end: Annotated[AwareDatetime, BeforeValidator(parse_time)] = Field(alias="desiredEnd")


class WaitlistItem(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    resource_id: str
    desired_start: AwareDatetime
    desired_end: AwareDatetime
    status: Literal["WAITING", "OFFERED", "CLAIMED", "OFFER_EXPIRED", "CANCELLED"]
    created_at: AwareDatetime
    position: int | None

    @model_validator(mode="after")
    def terminal_position(self) -> "WaitlistItem":
        if self.status in ("CLAIMED", "OFFER_EXPIRED", "CANCELLED"):
            self.position = None
        return self


class PersonalWaitlist(BaseModel):
    items: list[WaitlistItem]
