"""Internal Waitlist request and response shapes from the SCRUM-98 contract."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.schemas import MAX_ID, parse_time


def _database_id(value: str) -> str:
    if int(value) > MAX_ID:
        raise ValueError("ID exceeds the database integer range.")
    return value


def _operation_id(value: object) -> UUID:
    if not isinstance(value, str):
        raise ValueError("Use a UUID string for the operation ID.")
    return UUID(value)


DatabaseId = Annotated[
    str,
    Field(strict=True, pattern=r"^[1-9][0-9]*$", max_length=19),
    AfterValidator(_database_id),
]
OperationId = Annotated[UUID, BeforeValidator(_operation_id)]
QueueTime = Annotated[AwareDatetime, BeforeValidator(parse_time)]


class _InternalModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")


class QueueSelectionRequest(_InternalModel):
    operation_id: OperationId
    resource_id: DatabaseId
    desired_start: QueueTime
    desired_end: QueueTime
    excluded_entry_ids: list[DatabaseId]


class QueueCandidate(_InternalModel):
    id: DatabaseId
    user_id: DatabaseId
    resource_id: DatabaseId
    desired_start: QueueTime
    desired_end: QueueTime


class QueueSelectionResponse(_InternalModel):
    operation_id: OperationId
    entry: QueueCandidate | None


class QueueAcknowledgmentRequest(_InternalModel):
    operation_id: OperationId
    entry_id: DatabaseId
    offer_id: DatabaseId


class QueueAcknowledgmentResponse(QueueAcknowledgmentRequest):
    status: Literal["OFFERED"]


class QueueClaimResponse(QueueAcknowledgmentRequest):
    status: Literal["CLAIMED"]


class OfferLeaveResponse(QueueAcknowledgmentRequest):
    outcome: Literal["LEAVE_RECORDED", "CLAIMED", "CLOSED"]


OfferClosureOutcome = Literal["DECLINED", "EXPIRED", "LEFT", "INVALIDATED"]


class OfferClosureRequest(QueueAcknowledgmentRequest):
    outcome: OfferClosureOutcome


class OfferClosureResponse(OfferClosureRequest):
    status: Literal["CANCELLED", "OFFER_EXPIRED"]


class OfferStateResponse(QueueAcknowledgmentRequest):
    status: Literal["OFFERED", "CLAIMED", "CANCELLED", "OFFER_EXPIRED"]
