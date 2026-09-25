import logging
from collections.abc import Awaitable, Callable

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute


logger = logging.getLogger(__name__)


def field_error(field: str, code: str, message: str) -> dict[str, str]:
    return {"field": field, "code": code, "message": message}


def auth_error(
    status_code: int,
    code: str,
    message: str,
    field_errors: list[dict[str, str]] | None = None,
) -> HTTPException:
    headers = {"Cache-Control": "no-store"}
    if status_code == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message, "fieldErrors": field_errors or []},
        headers=headers,
    )


class AuthContractRoute(APIRoute):
    """Keep unexpected auth failures private and return the documented error shape."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original_handler = super().get_route_handler()

        async def route_handler(request: Request) -> Response:
            try:
                response = await original_handler(request)
            except HTTPException:
                raise
            except Exception as exc:
                # Logging the exception itself could include rejected input or SQL values.
                logger.error("Authentication endpoint failed: %s", type(exc).__name__)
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
