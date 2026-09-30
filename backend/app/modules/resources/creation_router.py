"""Administrator-only resource creation, separate from the catalog router."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auth.dependencies import require_administrator
from app.modules.resources.creation_errors import ResourceCreationRoute
from app.modules.resources.creation_repository import add_resource
from app.modules.resources.creation_schemas import ResourceCreate, ResourceResponse

router = APIRouter(
    prefix="/api/v1/resources", tags=["resources"], route_class=ResourceCreationRoute
)


@router.post(
    "",
    status_code=201,
    response_model=ResourceResponse,
    dependencies=[Depends(require_administrator)],
    responses={401: {"description": "Authentication required or invalid"},
               403: {"description": "Administrator role required"}},
)
def create_resource(
    body: ResourceCreate,
    db: Annotated[Session, Depends(get_db)],
) -> ResourceResponse:
    return ResourceResponse.model_validate(add_resource(db, body))
