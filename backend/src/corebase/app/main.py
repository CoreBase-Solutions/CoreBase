"""FastAPI application factory, module composition, SPA serving, and uvicorn launcher."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.admin_router import admin_router
from corebase.core.attachments_service import register_attachment_guard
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
        from corebase.connectors.mrp_inventory import mrp_inventory_router
        from corebase.modules.inventory.router import inventory_router
        from corebase.modules.inventory.wms_router import wms_router
        from corebase.modules.mrp.router import mrp_router

        app.include_router(inventory_router)
        app.include_router(wms_router)
        app.include_router(mrp_router)
        app.include_router(mrp_inventory_router)
        app.include_router(inventory_exports_router)
        app.include_router(inventory_imports_router)

    if "purchase" in enabled:
        from corebase.modules.purchase.router import purchase_router

        app.include_router(purchase_router)

    if "accounting" in enabled:
        from corebase.connectors.accounting_drafts import accounting_localization_router
        from corebase.connectors.auto_gl import register_auto_gl_hooks
        from corebase.connectors.az_tax_2026 import az_tax_2026_router
        from corebase.connectors.compliance_2027_2030 import compliance_router
        from corebase.connectors.exports import accounting_exports_router
        from corebase.connectors.hr_payroll_az import az_payroll_calc_router, hr_payroll_az_router
        from corebase.connectors.pos_ekassa import pos_ekassa_router
        from corebase.modules.accounting.router import accounting_router
        from corebase.modules.assets.router import assets_router
        from corebase.modules.banking.router import banking_router
        from corebase.modules.cash.router import cash_router
        from corebase.modules.expenses.router import expenses_router
        from corebase.modules.hr.router import hr_router
        from corebase.modules.pos.router import pos_router

        app.include_router(accounting_router)
        app.include_router(accounting_localization_router)
        app.include_router(accounting_exports_router)
        app.include_router(az_tax_2026_router)
        app.include_router(az_payroll_calc_router)
        app.include_router(compliance_router)
        app.include_router(cash_router)
        app.include_router(banking_router)
        app.include_router(expenses_router)
        app.include_router(hr_router)
        app.include_router(hr_payroll_az_router)
        app.include_router(assets_router)
        app.include_router(pos_router)
        app.include_router(pos_ekassa_router)
        register_auto_gl_hooks()

    if "invoicing" in enabled:
        from corebase.connectors.az_tax_2026 import az_eqaime_invoicing_router

        app.include_router(az_eqaime_invoicing_router)

    if "purchase" in enabled:
        from corebase.connectors.az_tax_2026 import az_eqaime_purchase_router

        app.include_router(az_eqaime_purchase_router)

    if {"accounting", "invoicing", "purchase"}.issubset(enabled):
        from corebase.connectors.banking_reconcile import banking_tx_reconcile_router

        app.include_router(banking_tx_reconcile_router)

    # Vertical modules mount via Plugin SDK v1
    from corebase.connectors.education_plugin import register_education_plugin
    from corebase.core.plugins import mount_registered_plugins

    register_education_plugin()
    mount_registered_plugins(app, enabled)

    if {"crm", "sales"}.issubset(enabled):
        from corebase.connectors.crm_sales import crm_sales_router

        app.include_router(crm_sales_router)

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


def _register_attachment_guards() -> None:
    """Register company-scope and immutability guards for business attachments."""

    def _parse_uuid(raw: str) -> UUID | None:
        try:
            return UUID(raw)
        except ValueError:
            return None

    async def _company_guard(_session: AsyncSession, resource_id: str) -> tuple[UUID | None, bool]:
        return _parse_uuid(resource_id), False

    async def _invoice_guard(session: AsyncSession, resource_id: str) -> tuple[UUID | None, bool]:
        from corebase.modules.invoicing.models import Invoice

        uid = _parse_uuid(resource_id)
        if uid is None:
            return None, False
        inv = await session.get(Invoice, uid)
        if inv is None:
            return None, False
        return inv.company_id, inv.status == "void"

    async def _bill_guard(session: AsyncSession, resource_id: str) -> tuple[UUID | None, bool]:
        from corebase.modules.purchase.models import PurchaseBill

        uid = _parse_uuid(resource_id)
        if uid is None:
            return None, False
        bill = await session.get(PurchaseBill, uid)
        if bill is None:
            return None, False
        return bill.company_id, bill.status in ("paid", "void")

    async def _je_guard(session: AsyncSession, resource_id: str) -> tuple[UUID | None, bool]:
        from corebase.modules.accounting.models import JournalEntry

        uid = _parse_uuid(resource_id)
        if uid is None:
            return None, False
        entry = await session.get(JournalEntry, uid)
        if entry is None:
            return None, False
        return entry.company_id, entry.status == "posted"

    async def _so_guard(session: AsyncSession, resource_id: str) -> tuple[UUID | None, bool]:
        from corebase.modules.sales.models import SalesOrder

        uid = _parse_uuid(resource_id)
        if uid is None:
            return None, False
        order = await session.get(SalesOrder, uid)
        return (order.company_id, False) if order is not None else (None, False)

    async def _po_guard(session: AsyncSession, resource_id: str) -> tuple[UUID | None, bool]:
        from corebase.modules.purchase.models import PurchaseOrder

        uid = _parse_uuid(resource_id)
        if uid is None:
            return None, False
        order = await session.get(PurchaseOrder, uid)
        return (order.company_id, False) if order is not None else (None, False)

    async def _student_guard(session: AsyncSession, resource_id: str) -> tuple[UUID | None, bool]:
        from corebase.modules.education.models import Student

        uid = _parse_uuid(resource_id)
        if uid is None:
            return None, False
        st = await session.get(Student, uid)
        return (st.company_id, False) if st is not None else (None, False)

    async def _app_guard(session: AsyncSession, resource_id: str) -> tuple[UUID | None, bool]:
        from corebase.modules.education.models import StudyApplication

        uid = _parse_uuid(resource_id)
        if uid is None:
            return None, False
        app_row = await session.get(StudyApplication, uid)
        return (app_row.company_id, False) if app_row is not None else (None, False)

    register_attachment_guard("company", _company_guard)
    register_attachment_guard("invoice", _invoice_guard)
    register_attachment_guard("purchase_bill", _bill_guard)
    register_attachment_guard("journal_entry", _je_guard)
    register_attachment_guard("sales_order", _so_guard)
    register_attachment_guard("purchase_order", _po_guard)
    register_attachment_guard("student", _student_guard)
    register_attachment_guard("application", _app_guard)


def create_app() -> FastAPI:
    cfg = get_settings()
    validate_production_settings(cfg)
    if cfg.env == "production":
        lic = current_license(cfg)
        if not lic.is_valid:
            raise RuntimeError(f"Invalid production license: {lic.reason or lic.mode}")

    from corebase.core.hooks import clear_hooks

    clear_hooks()
    _register_attachment_guards()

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
    from corebase.core.webhooks import webhooks_router

    app.include_router(core_imports_router)
    app.include_router(az_fx_router)
    app.include_router(webhooks_router)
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
