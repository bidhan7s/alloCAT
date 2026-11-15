"""Request and response shapes for Reservation offer leave decisions."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class OfferLeaveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID = Field(alias="operationId")
    entry_id: str = Field(alias="entryId", strict=True, pattern=r"^[1-9][0-9]*$", max_length=19)
    user_id: str = Field(alias="userId", strict=True, pattern=r"^[1-9][0-9]*$", max_length=19)

    @field_validator("entry_id", "user_id")
    @classmethod
    def positive_bigint(cls, value: str) -> str:
        if int(value) > 9223372036854775807:
            raise ValueError("ID exceeds database range")
        return value



class OfferLeaveResult(BaseModel):
    operation_id: UUID = Field(alias="operationId")
    entry_id: str = Field(alias="entryId")
    offer_id: str = Field(alias="offerId")
    outcome: Literal["LEAVE_RECORDED", "CLAIMED", "CLOSED"]
