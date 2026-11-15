"""Waitlist-only access to offered-entry leave decisions."""

from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.modules.reservations.errors import reservation_error


def require_waitlist_service(
    request: Request, settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    expected = settings.reservation_internal_token
    if expected is None:
        raise reservation_error(503, "INTERNAL_SERVICE_UNAVAILABLE", "Internal access is unavailable.")
    headers = request.headers.getlist("authorization")
    parts = headers[0].split(" ") if len(headers) == 1 else []
    if (len(parts) != 2 or parts[0].lower() != "service" or not parts[1].isascii()
            or not compare_digest(parts[1], expected.get_secret_value())):
        error = reservation_error(401, "INVALID_SERVICE_CREDENTIAL", "Service authentication is required.")
        error.headers = {"WWW-Authenticate": "Service"}
        raise error
