"""Dependency for SCRUM-86 internal routes; public student auth stays separate."""

from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader

from app.config import Settings, get_settings

service_header = APIKeyHeader(
    name="Authorization", scheme_name="ReservationService", auto_error=False,
    description="Reservation-only credential: Service <opaque-token>. Human JWTs are rejected.",
)


def require_reservation_service(
    request: Request, settings: Annotated[Settings, Depends(get_settings)],
    _credential: Annotated[str | None, Depends(service_header)],
) -> None:
    expected = settings.internal_token
    if expected is None:
        raise HTTPException(
            503, {"code": "INTERNAL_SERVICE_UNAVAILABLE", "message": "Internal access is unavailable.",
                  "fieldErrors": [], "retryable": True},
            headers={"Retry-After": "5", "Cache-Control": "no-store"},
        )
    headers = request.headers.getlist("authorization")
    parts = headers[0].split(" ") if len(headers) == 1 else []
    if (
        len(parts) != 2 or parts[0].lower() != "service" or not parts[1].isascii()
        or not compare_digest(parts[1], expected.get_secret_value())
    ):
        raise HTTPException(
            401, {"code": "INVALID_SERVICE_CREDENTIAL",
                  "message": "Service authentication is required.", "fieldErrors": []},
            headers={"WWW-Authenticate": "Service", "Cache-Control": "no-store"},
        )
