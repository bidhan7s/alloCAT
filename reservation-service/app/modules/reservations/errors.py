"""Preserve the existing booking API's structured error responses."""

import logging
from collections.abc import Awaitable, Callable

from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

logger = logging.getLogger(__name__)


def reservation_error(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, str] | None = None,
) -> HTTPException:
    """Build a booking error using the frontend's existing error format."""
    body: dict[str, object] = {"code": code, "message": message, "fieldErrors": []}
    if details is not None:
        body["details"] = details
    return HTTPException(status_code=status_code, detail=body)


class ReservationContractRoute(APIRoute):
    """Wrap booking endpoints to preserve validation and unexpected-error responses."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original_handler = super().get_route_handler()

        async def route_handler(request: Request) -> Response:
            try:
                response = await original_handler(request)
            except HTTPException as exc:
                exc.headers = {
                    **(exc.headers or {}),
                    "Cache-Control": "no-store",
                }
                raise
            except RequestValidationError as exc:
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": {
                            "code": "VALIDATION_ERROR",
                            "message": "Check the highlighted fields.",
                            "fieldErrors": [
                                {
                                    "field": str(err["loc"][-1]),
                                    "code": err["type"].upper(),
                                    "message": err["msg"],
                                }
                                for err in exc.errors()
                            ],
                        }
                    },
                    headers={"Cache-Control": "no-store"},
                )
            except Exception as exc:
                # Log only the exception type, not input or database values.
                logger.error("Reservation endpoint failed: %s", type(exc).__name__)
                return JSONResponse(
                    status_code=500,
                    content={
                        "detail": {
                            "code": "INTERNAL_ERROR",
                            "message": "Something went wrong. Please try again.",
                            "fieldErrors": [],
                        }
                    },
                    headers={"Cache-Control": "no-store"},
                )
            response.headers["Cache-Control"] = "no-store"
            return response

        return route_handler
