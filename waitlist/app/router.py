"""Authenticated join, owner-list, and leave endpoints for SCRUM-82."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.auth import CurrentStudent, get_bearer_token, get_current_student
from app.config import Settings, get_settings
from app.database import get_db
from app.errors import WaitlistRoute, waitlist_error
from app.schemas import MAX_ID, PersonalWaitlist, WaitlistItem, WaitlistJoin
from app.service import join_waitlist, leave_waitlist, list_personal
from app.service_clients import check_resource, check_unavailable, fetch_booking_rules
from app.offer_client import request_offer_leave

router = APIRouter(prefix="/api/v1/waitlists", tags=["waitlists"], route_class=WaitlistRoute)


@dataclass(frozen=True)
class JoinContext:
    user_id: int
    data: WaitlistJoin


async def get_join_context(
    body: WaitlistJoin,
    student: Annotated[CurrentStudent, Depends(get_current_student)],
    token: Annotated[str, Depends(get_bearer_token)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JoinContext:
    async with httpx.AsyncClient(follow_redirects=False) as client:
        await check_resource(body.resource_id, token, client, settings)
        rules = await fetch_booking_rules(token, client, settings)
        now = datetime.now(UTC)
        if body.desired_end <= body.desired_start or body.desired_start < now:
            raise waitlist_error(
                422, "INVALID_TIME_RANGE", "Start must be before end and not in the past.",
            )
        duration = body.desired_end - body.desired_start
        if not (timedelta(minutes=rules.minimum_minutes) <= duration
                <= timedelta(minutes=rules.maximum_minutes)):
            raise waitlist_error(
                422, "DURATION_OUT_OF_RANGE",
                f"Bookings run {rules.minimum_minutes} to {rules.maximum_minutes} minutes.",
            )
        if body.desired_start > now + timedelta(days=rules.advance_days):
            raise waitlist_error(
                422, "OUTSIDE_BOOKING_WINDOW",
                f"Bookings may start at most {rules.advance_days} days ahead.",
            )
        await check_unavailable(
            body.resource_id, body.desired_start, body.desired_end, token, client, settings,
        )
    return JoinContext(int(student.id), body)


@router.post("", status_code=201, response_model=WaitlistItem)
def join(
    context: Annotated[JoinContext, Depends(get_join_context)],
    db: Annotated[Session, Depends(get_db)],
) -> WaitlistItem:
    return join_waitlist(db, context.user_id, context.data)


@router.get("", response_model=PersonalWaitlist)
def personal(
    student: Annotated[CurrentStudent, Depends(get_current_student)],
    db: Annotated[Session, Depends(get_db)],
) -> PersonalWaitlist:
    return list_personal(db, int(student.id))


@router.delete("/{entry_id}", response_model=WaitlistItem)
def leave(
    entry_id: Annotated[int, Path(gt=0, le=MAX_ID)],
    student: Annotated[CurrentStudent, Depends(get_current_student)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WaitlistItem:
    def decide(binding):
        with httpx.Client(trust_env=False) as client:
            return request_offer_leave(binding, client, settings)

    return leave_waitlist(db, int(student.id), entry_id, decide_offer_leave=decide)
