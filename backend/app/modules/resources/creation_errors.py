"""Keep resource-creation failures in the shared API error envelope."""

import logging
from collections.abc import Awaitable, Callable

from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute


logger = logging.getLogger(__name__)


class ResourceCreationRoute(APIRoute):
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
                    content={"detail": {
                        "code": "VALIDATION_ERROR",
                        "message": "Check the highlighted fields.",
                        "fieldErrors": [
                            {"field": ".".join(str(part) for part in error["loc"][1:]) or "body",
                             "code": error["type"].upper(), "message": error["msg"]}
                            for error in exc.errors()
                        ],
                    }},
                    headers={"Cache-Control": "no-store"},
                )
            except Exception as exc:
                # SQL exceptions may contain submitted values; log only their type.
                logger.error("Resource creation failed: %s", type(exc).__name__)
                return JSONResponse(
                    status_code=500,
                    content={"detail": {
                        "code": "INTERNAL_ERROR",
                        "message": "Something went wrong. Please try again.",
                        "fieldErrors": [],
                    }},
                    headers={"Cache-Control": "no-store"},
                )
            response.headers["Cache-Control"] = "no-store"
            return response

        return route_handler
