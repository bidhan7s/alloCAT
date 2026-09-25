"""JSON registration/login endpoints and protected current-user endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auth.dependencies import CurrentUser
from app.modules.auth.errors import AuthContractRoute
from app.modules.auth.schemas import (
    LoginBody,
    LoginResponse,
    PublicUser,
    RegistrationBody,
    public_user,
)
from app.modules.auth.security import ACCESS_TOKEN_SECONDS, create_access_token
from app.modules.auth.service import authenticate, register_student
from app.modules.auth.validation import login_data, registration_data


auth_router = APIRouter(prefix="/api/v1/auth", tags=["auth"], route_class=AuthContractRoute)
users_router = APIRouter(prefix="/api/v1/users", tags=["users"], route_class=AuthContractRoute)


@auth_router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=PublicUser,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": RegistrationBody.model_json_schema()}},
        }
    },
)
async def register(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PublicUser:
    data = await registration_data(request)
    user = register_student(db, data)
    response.headers["Cache-Control"] = "no-store"
    return public_user(user)


@auth_router.post(
    "/login",
    response_model=LoginResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": LoginBody.model_json_schema()}},
        }
    },
)
async def login(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> LoginResponse:
    data = await login_data(request)
    user = authenticate(db, data)
    response.headers["Cache-Control"] = "no-store"
    return LoginResponse(
        accessToken=create_access_token(user.id),
        tokenType="bearer",
        expiresIn=ACCESS_TOKEN_SECONDS,
    )


@users_router.get("/me", response_model=PublicUser)
def read_current_user(response: Response, user: CurrentUser) -> PublicUser:
    response.headers["Cache-Control"] = "no-store"
    return public_user(user)
