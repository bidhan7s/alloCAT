"""Service authenticated queue selection and offer acknowledgment endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.claim_service import record_claim
from app.errors import WaitlistRoute
from app.internal_auth import require_reservation_service
from app.internal_schemas import (
    QueueAcknowledgmentRequest,
    QueueAcknowledgmentResponse,
    QueueClaimResponse,
    QueueSelectionRequest,
    QueueSelectionResponse,
)
from app.internal_service import acknowledge_queue_offer, select_queue_entry

router = APIRouter(
    prefix="/api/v1/internal/waitlists",
    tags=["internal-waitlists"],
    route_class=WaitlistRoute,
    dependencies=[Depends(require_reservation_service)],
)


@router.post("/select", response_model=QueueSelectionResponse)
def select_candidate(
    body: QueueSelectionRequest,
    db: Annotated[Session, Depends(get_db)],
) -> QueueSelectionResponse:
    result = select_queue_entry(
        db, body.operation_id, int(body.resource_id), body.desired_start, body.desired_end,
        excluded_entry_ids=tuple(int(entry_id) for entry_id in body.excluded_entry_ids),
    )
    return QueueSelectionResponse.model_validate(result)


@router.post("/acknowledge", response_model=QueueAcknowledgmentResponse)
def acknowledge_offer(
    body: QueueAcknowledgmentRequest,
    db: Annotated[Session, Depends(get_db)],
) -> QueueAcknowledgmentResponse:
    result = acknowledge_queue_offer(
        db, body.operation_id, int(body.entry_id), int(body.offer_id),
    )
    return QueueAcknowledgmentResponse.model_validate(result)


@router.post("/claim", response_model=QueueClaimResponse)
def claim_entry(
    body: QueueAcknowledgmentRequest,
    db: Annotated[Session, Depends(get_db)],
) -> QueueClaimResponse:
    return QueueClaimResponse.model_validate(record_claim(
        db, body.operation_id, int(body.entry_id), int(body.offer_id),
    ))
