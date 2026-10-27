"""Waitlist HTTP errors without rejected input or dependency internals."""

from collections.abc import Awaitable, Callable
import logging

from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError, TimeoutError

logger = logging.getLogger(__name__)


def waitlist_error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, detail={"code": code, "message": message, "fieldErrors": []})


def dependency_unavailable(code: str, message: str) -> HTTPException:
    error = waitlist_error(503, code, message)
    error.detail["retryable"] = True
    error.headers = {"Retry-After": "5"}
    return error


class WaitlistRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def wrapped(request: Request) -> Response:
            try:
                response = await handler(request)
            except RequestValidationError as exc:
                response = JSONResponse(status_code=422, content={"detail": {
                    "code": "VALIDATION_ERROR",
                    "message": "Check the highlighted fields.",
                    "fieldErrors": [
                        {"field": str(error["loc"][-1]), "code": "INVALID_VALUE",
                         "message": "This field is invalid."}
                        for error in exc.errors()
                    ],
                }})
            except (DisconnectionError, InterfaceError, OperationalError, TimeoutError) as exc:
                error = dependency_unavailable(
                    "WAITLIST_STORAGE_UNAVAILABLE", "The waitlist is unavailable. Please try again.",
                )
                error.headers["Cache-Control"] = "no-store"
                raise error from exc
            except HTTPException as exc:
                if isinstance(exc.detail, dict):
                    exc.detail.setdefault("fieldErrors", [])
                exc.headers = {**(exc.headers or {}), "Cache-Control": "no-store"}
                raise
            except Exception as exc:
                logger.error("Waitlist endpoint failed: %s", type(exc).__name__)
                response = JSONResponse(status_code=500, content={"detail": {
                    "code": "INTERNAL_ERROR", "message": "Something went wrong. Please try again.",
                    "fieldErrors": [],
                }})
            response.headers["Cache-Control"] = "no-store"
            return response

        return wrapped
