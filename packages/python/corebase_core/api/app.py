"""FastAPI application factory — Phase 1 Platform Core API (ADR-0006).

- OpenAPI 3.1 generated automatically and served interactively (ADR-0006).
- RFC 9457-style JSON errors with a stable shape (fail safely — unexpected
  errors are logged server-side and return a generic 500; internals never
  leak into responses).
- Session auth (Bearer or httpOnly cookie); tenant context server-derived;
  every protected route authorizes through PolicyService (INV-15/INV-21).
- No business-module routes: Phase 1 is Platform Core only (§30).
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from ..db import get_session_factory
from ..feature_settings import SettingsServiceError
from ..settings import get_settings
from .routes import approvals, auth, modules, platform, storage_settings, users, webhooks
from .security import SESSION_COOKIE
from .web import router as web_router

logger = logging.getLogger("corebase.api")


class Problem(BaseModel):
    """RFC 9457-flavoured error body (stable shape, no internals)."""

    type: str = "about:blank"
    title: str
    status: int
    detail: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from ..db import dispose_engines

    yield
    await dispose_engines()


def create_app(*, extra_routers: Sequence[APIRouter] = ()) -> FastAPI:
    """Build the Platform Core API.

    ``extra_routers`` is the sanctioned composition seam for higher layers
    (ADR-0019): the Platform Core NEVER imports the Business Foundation or
    business modules (INV-01) — a deployment's composition root mounts their
    routers explicitly, e.g. ``create_app(extra_routers=foundation_routers())``.
    Passing nothing yields the Phase 1 core API exactly as before.
    """
    settings = get_settings()
    # Production hardening: interactive docs/OpenAPI are a development surface.
    expose_docs = settings.env != "production"
    app = FastAPI(
        title="CoreBase Platform Core API",
        version="0.1.0",
        description="Phase 1 Platform Core — tenancy, identity, RBAC, audit, "
        "module lifecycle, events, jobs, approvals, storage, settings.",
        docs_url="/api/docs" if expose_docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if expose_docs else None,
        lifespan=lifespan,
    )

    for router in (
        auth.router,
        users.router,
        modules.router,
        approvals.router,
        platform.router,
        storage_settings.router,
        webhooks.router,
        *extra_routers,
    ):
        app.include_router(router, prefix="/api/v1")

    @app.get("/api/v1/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "corebase-platform-core"}

    @app.get("/api/v1/ready", tags=["health"])
    async def ready() -> JSONResponse:
        try:
            async with asyncio.timeout(3):
                async with get_session_factory(get_settings())() as session:
                    await session.execute(text("SELECT 1"))
            return JSONResponse({"status": "ready"})
        except Exception:
            return JSONResponse({"status": "unavailable"}, status_code=503)

    # Minimal web shell (no /api prefix; server-rendered, session-cookie auth).
    app.include_router(web_router)

    @app.exception_handler(status.HTTP_401_UNAUTHORIZED)
    async def auth_problem_handler(request: Request, exc: Any) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content=Problem(
                title="Unauthorized", status=401, detail=str(getattr(exc, "detail", ""))
            ).model_dump(),
        )

    @app.exception_handler(PermissionError)
    async def permission_problem_handler(request: Request, exc: PermissionError) -> JSONResponse:
        """Shared authorization-error mapping (F-07/F-11).

        Any PolicyService denial that reaches the transport layer uncaught
        maps to 403 — NEVER 500. Route-level handlers may pre-empt this with
        a more specific mapping (e.g. approval decision conflicts), but no
        authorization failure may masquerade as a server error.
        """
        logger.info("policy denial on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=Problem(title="Forbidden", status=403, detail=None).model_dump(),
        )

    @app.exception_handler(Exception)
    async def unhandled_problem_handler(request: Request, exc: Exception) -> JSONResponse:
        # Fail safely: log server-side, return a generic problem (§53).
        logger.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content=Problem(
                title="Internal Server Error",
                status=500,
                detail="An unexpected error occurred.",
            ).model_dump(),
        )

    @app.exception_handler(SettingsServiceError)
    async def settings_problem_handler(request: Request, exc: SettingsServiceError) -> JSONResponse:
        """Settings value-contract violations are client errors (H-05/V-01).

        Oversized or unserializable settings values must surface as 413 — not
        as an unhandled 500 — regardless of which code path raised (route
        guard or service bound)."""
        return JSONResponse(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            content=Problem(
                title="Content Too Large",
                status=413,
                detail=str(exc),
            ).model_dump(),
        )

    return app


app = create_app()


__all__ = ["SESSION_COOKIE", "Problem", "app", "create_app"]
