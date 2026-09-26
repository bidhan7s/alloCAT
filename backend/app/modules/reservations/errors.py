"""Reservation errors in the shared envelope, plus a route class that keeps it."""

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
    body: dict[str, object] = {"code": code, "message": message, "fieldErrors": []}
    if details is not None:
        body["details"] = details
    return HTTPException(status_code=status_code, detail=body)


class ReservationContractRoute(APIRoute):
    """Return the shared envelope for validation and unexpected failures."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original_handler = super().get_route_handler()

        async def route_handler(request: Request) -> Response:
            try:
                response = await original_handler(request)
            except HTTPException:
                raise
            except RequestValidationError as exc:
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": {
                            "code": "VALIDATION_ERROR",
                            "message": "Check the highlighted fields.",
                            "fieldErrors": [
                                # loc starts with "body"
                                {"field": str(err["loc"][-1]), "code": err["type"].upper(),
                                 "message": err["msg"]}
                                for err in exc.errors()
                            ],
                        }
                    },
                    headers={"Cache-Control": "no-store"},
                )
            except Exception as exc:
                # Logging the exception itself could include rejected input or SQL values.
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
