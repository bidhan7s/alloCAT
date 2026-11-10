"""Minimal account/resource snapshots; no user impersonation or writes."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.resource import Resource
from app.modules.internal.auth import InternalRoute, internal_error, require_reservation_service
from app.modules.users.models import User

router = APIRouter(
    prefix="/api/v1/internal", tags=["internal"], route_class=InternalRoute,
    dependencies=[Depends(require_reservation_service)],
)
RecordId = Annotated[int, Path(gt=0, le=9223372036854775807)]


class AccountSnapshot(BaseModel):
    id: str
    role: Literal["student", "administrator"]
    status: Literal["ACTIVE", "SUSPENDED"]


class ResourceSnapshot(BaseModel):
    id: str
    kind: Literal["ROOM", "EQUIPMENT"]
    status: Literal["ACTIVE", "DISABLED", "MAINTENANCE", "RETIRED"]


@router.get("/users/{user_id}", response_model=AccountSnapshot)
def read_account(user_id: RecordId, db: Annotated[Session, Depends(get_db)]) -> AccountSnapshot:
    try:
        user = db.get(User, user_id)
    except SQLAlchemyError as exc:
        raise internal_error(503, "ACCOUNT_CHECK_UNAVAILABLE", "Account lookup is unavailable.") from exc
    if user is None:
        raise internal_error(404, "ACCOUNT_NOT_FOUND", "That account does not exist.")
    return AccountSnapshot(id=str(user.id), role=user.role, status=user.status)


@router.get("/resources/{resource_id}", response_model=ResourceSnapshot)
def read_resource(
    resource_id: RecordId, db: Annotated[Session, Depends(get_db)],
) -> ResourceSnapshot:
    try:
        resource = db.get(Resource, resource_id)
    except SQLAlchemyError as exc:
        raise internal_error(
            503, "RESOURCE_SERVICE_UNAVAILABLE", "Resource lookup is unavailable.",
        ) from exc
    if resource is None:
        raise internal_error(404, "RESOURCE_NOT_FOUND", "That resource does not exist.")
    return ResourceSnapshot(id=str(resource.id), kind=resource.kind, status=resource.status)
