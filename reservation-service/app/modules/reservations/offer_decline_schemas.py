"""Public response for a saved offer decline."""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field


class OfferDeclined(BaseModel):
    id: str
    status: Literal["DECLINED"]
    closed_at: AwareDatetime = Field(alias="closedAt")
