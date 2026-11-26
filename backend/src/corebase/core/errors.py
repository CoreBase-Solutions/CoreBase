"""Domain exceptions and RFC 9457 application/problem+json handlers."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class CoreBaseError(Exception):
    status_code: int = 400
    error_type: str = "about:blank"
    title: str = "Application error"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class UnauthorizedError(CoreBaseError):
    status_code = 401
    error_type = "https://corebase.local/errors/unauthorized"
    title = "Unauthorized"


class ForbiddenError(CoreBaseError):
    status_code = 403
    error_type = "https://corebase.local/errors/forbidden"
    title = "Forbidden"


class NotFoundError(CoreBaseError):
    status_code = 404
    error_type = "https://corebase.local/errors/not-found"
    title = "Not found"


class ConflictError(CoreBaseError):
    status_code = 409
    error_type = "https://corebase.local/errors/conflict"
    title = "Conflict"


class ValidationError(CoreBaseError):
    status_code = 422
    error_type = "https://corebase.local/errors/validation"
    title = "Validation error"


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(CoreBaseError)
    async def _handle_domain_error(request: Request, exc: CoreBaseError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            media_type="application/problem+json",
            content={
                "type": exc.error_type,
                "title": exc.title,
                "status": exc.status_code,
                "detail": exc.detail,
                "instance": str(request.url.path),
            },
        )
