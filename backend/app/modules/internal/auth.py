"""Authenticate a service credential separately from human bearer JWTs."""

from collections.abc import Awaitable, Callable
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import APIKeyHeader

from app.core.config import settings

service_header = APIKeyHeader(
    name="Authorization", scheme_name="ReservationService", auto_error=False,
    description="Reservation-only credential: Service <opaque-token>. Human JWTs are rejected.",
)


def internal_error(status: int, code: str, message: str) -> HTTPException:
    headers = {"Cache-Control": "no-store"}
    detail: dict[str, object] = {"code": code, "message": message, "fieldErrors": []}
    if status == 401:
        headers["WWW-Authenticate"] = "Service"
    if status == 503:
        headers["Retry-After"] = "5"
        detail["retryable"] = True
    return HTTPException(status, detail, headers=headers)


def require_reservation_service(
    request: Request, _credential: Annotated[str | None, Depends(service_header)],
) -> None:
    """This credential grants internal reads only; it is never a user identity."""
    expected = settings.backend_internal_token
    if expected is None:
        raise internal_error(503, "INTERNAL_SERVICE_UNAVAILABLE", "Internal access is unavailable.")
    headers = request.headers.getlist("authorization")
    parts = headers[0].split(" ") if len(headers) == 1 else []
    if (
        len(parts) != 2 or parts[0].lower() != "service" or not parts[1].isascii()
        or not compare_digest(parts[1], expected.get_secret_value())
    ):
        raise internal_error(401, "INVALID_SERVICE_CREDENTIAL", "Service authentication is required.")


class InternalRoute(APIRoute):
    """Keep internal errors private, structured, and uncacheable."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                response = await handler(request)
            except HTTPException as exc:
                exc.headers = {**(exc.headers or {}), "Cache-Control": "no-store"}
                raise
            except RequestValidationError:
                return JSONResponse(
                    status_code=422,
                    content={"detail": {"code": "VALIDATION_ERROR",
                                        "message": "Check the request fields.", "fieldErrors": []}},
                    headers={"Cache-Control": "no-store"},
                )
            response.headers["Cache-Control"] = "no-store"
            return response

        return handle
