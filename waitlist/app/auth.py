from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi import APIRouter
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.config import Settings, get_settings


bearer_scheme = HTTPBearer(
    auto_error=False,
    bearerFormat="JWT",
    description="Access token returned by the Allocat backend.",
)
router = APIRouter(prefix="/api/v1/waitlist", tags=["waitlist"])


class CurrentStudent(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    id: str = Field(pattern=r"^[1-9][0-9]*$", max_length=19)
    role: str = Field(min_length=1)

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if int(value) > 9223372036854775807:
            raise ValueError("Account ID exceeds bigint range")
        return value


def _auth_error(status_code: int, code: str, message: str) -> HTTPException:
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
        headers=headers,
    )


def _account_check_unavailable() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={
            "code": "ACCOUNT_CHECK_UNAVAILABLE",
            "message": "The account could not be verified. Retry the request.",
            "retryable": True,
        },
        headers={"Retry-After": "5"},
    )


async def fetch_current_student(
    token: str,
    client: httpx.AsyncClient,
    settings: Settings,
) -> CurrentStudent:
    try:
        response = await client.get(
            f"{settings.backend_api_url}/api/v1/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
    except httpx.RequestError as exc:
        raise _account_check_unavailable() from exc

    if response.status_code == 401:
        raise _auth_error(
            401,
            "INVALID_OR_INACTIVE_ACCOUNT",
            "The token is invalid, expired, or belongs to an inactive account.",
        )
    if response.status_code != 200:
        raise _account_check_unavailable()

    try:
        identity = CurrentStudent.model_validate(response.json())
    except (ValueError, ValidationError) as exc:
        raise _account_check_unavailable() from exc

    if identity.role != "student":
        raise _auth_error(403, "STUDENT_ROLE_REQUIRED", "A student account is required.")
    return identity


def get_bearer_token(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> str:
    authorization_headers = request.headers.getlist("authorization")
    if not authorization_headers:
        raise _auth_error(401, "AUTHENTICATION_REQUIRED", "Please sign in to continue.")
    if (
        len(authorization_headers) != 1
        or credentials is None
        or not credentials.credentials
        or any(character.isspace() for character in credentials.credentials)
    ):
        raise _auth_error(401, "INVALID_TOKEN", "Please sign in again.")
    if credentials.scheme.lower() != "bearer":
        raise _auth_error(401, "INVALID_TOKEN", "Please sign in again.")

    return credentials.credentials


async def get_current_student(
    token: Annotated[str, Depends(get_bearer_token)],
) -> CurrentStudent:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=settings.backend_timeout_seconds) as client:
            return await fetch_current_student(token, client, settings)
    except httpx.RequestError as exc:
        raise _account_check_unavailable() from exc


@router.get("/me", response_model=CurrentStudent)
async def read_current_student(
    student: Annotated[CurrentStudent, Depends(get_current_student)],
) -> CurrentStudent:
    return student
