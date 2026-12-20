"""FastAPI application factory, module composition, SPA serving, and uvicorn launcher."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from corebase.core.admin_router import admin_router
from corebase.core.config import get_settings, validate_production_settings
from corebase.core.db import configure_windows_event_loop, dispose_engines
from corebase.core.errors import register_error_handlers
from corebase.core.licensing import current_license
from corebase.core.middleware import register_middlewares
from corebase.core.router import router as core_router
from corebase.localization.router import localization_router


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    yield
    await dispose_engines()


def _mount_business_modules(app: FastAPI) -> None:
    cfg = get_settings()
    enabled = {m.strip().lower() for m in cfg.modules}
    lic = current_license(cfg)
    if lic.mode == "licensed":
        enabled &= set(lic.licensed_modules)
    elif not lic.is_valid:
        enabled = set()

    if "crm" in enabled:
        from corebase.modules.crm.router import crm_router

        app.include_router(crm_router)

    if "sales" in enabled:
        from corebase.modules.sales.router import sales_router

        app.include_router(sales_router)

    if "invoicing" in enabled:
        from corebase.connectors.banking_fx import bank_reconcile_router
        from corebase.connectors.exports import invoicing_exports_router
        from corebase.modules.invoicing.router import invoicing_router

        app.include_router(invoicing_router)
        app.include_router(invoicing_exports_router)
        app.include_router(bank_reconcile_router)

    if "inventory" in enabled:
        from corebase.connectors.exports import inventory_exports_router
        from corebase.connectors.imports import inventory_imports_router
        from corebase.modules.inventory.router import inventory_router

        app.include_router(inventory_router)
        app.include_router(inventory_exports_router)
        app.include_router(inventory_imports_router)

    if "purchase" in enabled:
        from corebase.modules.purchase.router import purchase_router

        app.include_router(purchase_router)

    if "accounting" in enabled:
        from corebase.connectors.accounting_drafts import accounting_localization_router
        from corebase.connectors.exports import accounting_exports_router
        from corebase.modules.accounting.router import accounting_router

        app.include_router(accounting_router)
        app.include_router(accounting_localization_router)
        app.include_router(accounting_exports_router)

    if "education" in enabled:
        from corebase.connectors.education_invoicing import education_exports_router
        from corebase.modules.education.router import education_router

        app.include_router(education_router)
        app.include_router(education_exports_router)

    if {"sales", "invoicing"}.issubset(enabled):
        from corebase.connectors.sales_invoicing import sales_invoicing_router

        app.include_router(sales_invoicing_router)

    if {"purchase", "inventory"}.issubset(enabled):
        from corebase.connectors.stock_handoff import purchase_inventory_router

        app.include_router(purchase_inventory_router)

    if {"sales", "inventory"}.issubset(enabled):
        from corebase.connectors.stock_handoff import sales_inventory_router

        app.include_router(sales_inventory_router)

    if {"invoicing", "accounting"}.issubset(enabled):
        from corebase.connectors.accounting_drafts import invoicing_accounting_router

        app.include_router(invoicing_accounting_router)

    if {"purchase", "accounting"}.issubset(enabled):
        from corebase.connectors.accounting_drafts import purchase_accounting_router

        app.include_router(purchase_accounting_router)

    if {"education", "invoicing"}.issubset(enabled):
        from corebase.connectors.education_invoicing import education_invoicing_router

        app.include_router(education_invoicing_router)


def _mount_spa(app: FastAPI) -> None:
    dist_dir = Path(get_settings().web_client_dir).resolve()
    index_html = dist_dir / "index.html"
    if not index_html.is_file():
        return

    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def _spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith("api/") or full_path in ("docs", "redoc", "openapi.json"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (dist_dir / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(dist_dir):
            return FileResponse(candidate)
        return FileResponse(index_html)


def create_app() -> FastAPI:
    cfg = get_settings()
    validate_production_settings(cfg)
    if cfg.env == "production":
        lic = current_license(cfg)
        if not lic.is_valid:
            raise RuntimeError(f"Invalid production license: {lic.reason or lic.mode}")

    is_prod = cfg.env == "production"
    app = FastAPI(
        title="CoreBase API",
        version="0.1.0",
        lifespan=_lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )
    register_middlewares(app)
    register_error_handlers(app)
    app.include_router(core_router)
    app.include_router(admin_router)
    app.include_router(localization_router)

    from corebase.connectors.banking_fx import az_fx_router
    from corebase.connectors.imports import core_imports_router

    app.include_router(core_imports_router)
    app.include_router(az_fx_router)
    _mount_business_modules(app)
    _mount_spa(app)
    return app


def run() -> None:
    configure_windows_event_loop()
    loop = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto"
    uvicorn.run(
        "corebase.app.main:create_app",
        factory=True,
        host="127.0.0.1",
        port=8000,
        loop=loop,
    )
