"""Reusable signed-in user dependency for protected FastAPI routes."""

from collections.abc import Callable
from enum import StrEnum
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auth import repository
from app.modules.auth.errors import auth_error
from app.modules.auth.security import decode_access_token
from app.modules.users.models import User


bearer_scheme = HTTPBearer(
    auto_error=False,
    bearerFormat="JWT",
    description="Access token returned by POST /api/v1/auth/login",
)


def get_current_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    """Return the current active database user; SCRUM-48 can depend on this function."""
    authorization_headers = request.headers.getlist("authorization")
    if not authorization_headers:
        raise auth_error(401, "AUTHENTICATION_REQUIRED", "Please sign in to continue.")
    if len(authorization_headers) != 1 or credentials is None:
        raise auth_error(401, "INVALID_TOKEN", "Please sign in again.")
    if credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise auth_error(401, "INVALID_TOKEN", "Please sign in again.")

    user_id = decode_access_token(credentials.credentials)
    if user_id == -1:
        raise auth_error(401, "TOKEN_EXPIRED", "Your session has expired. Please sign in again.")
    if user_id is None:
        raise auth_error(401, "INVALID_TOKEN", "Please sign in again.")
    user = repository.user_by_id(db, user_id)
    if user is None or user.status != "ACTIVE":
        raise auth_error(401, "INVALID_TOKEN", "Please sign in again.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


class Role(StrEnum):
    STUDENT = "student"
    ADMINISTRATOR = "administrator"


def require_roles(*allowed_roles: Role) -> Callable[..., User]:
    """Return the active database user only when their current role is allowed."""
    if not allowed_roles:
        raise ValueError("require_roles needs at least one role")

    def check_role(user: CurrentUser) -> User:
        if user.role not in allowed_roles:
            raise auth_error(403, "FORBIDDEN", "You do not have permission to perform this action.")
        return user

    return check_role


require_administrator = require_roles(Role.ADMINISTRATOR)
require_student = require_roles(Role.STUDENT)
