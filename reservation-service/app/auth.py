"""Reusable token, account, and permission dependencies."""

from collections.abc import Generator
from typing import Annotated

import httpx
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.accounts import CurrentAccount, fetch_current_account
from app.core.config import Settings, get_settings
from app.modules.reservations.errors import reservation_error


bearer_scheme = HTTPBearer(auto_error=False, bearerFormat="JWT")


def get_bearer_token(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> str:
    headers = request.headers.getlist("authorization")

    if not headers:
        error = reservation_error(
            401, "AUTHENTICATION_REQUIRED", "Please sign in to continue.",
        )
        error.headers = {"WWW-Authenticate": "Bearer"}
        raise error

    if (
        len(headers) != 1
        or credentials is None
        or not credentials.credentials
        or any(character.isspace() for character in credentials.credentials)
    ):
        error = reservation_error(
            401, "INVALID_TOKEN", "Please sign in again.",
        )
        error.headers = {"WWW-Authenticate": "Bearer"}
        raise error

    return credentials.credentials


def get_backend_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Generator[httpx.Client, None, None]:
    with httpx.Client(
        timeout=settings.backend_timeout_seconds,
        follow_redirects=False,
    ) as client:
        yield client


def get_current_account(
    token: Annotated[str, Depends(get_bearer_token)],
    client: Annotated[httpx.Client, Depends(get_backend_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CurrentAccount:
    return fetch_current_account(token, client, settings)


def require_student(
    account: Annotated[CurrentAccount, Depends(get_current_account)],
) -> CurrentAccount:
    if account.role != "student":
        raise reservation_error(
            403, "STUDENT_ROLE_REQUIRED", "A student account is required.",
        )
    return account
