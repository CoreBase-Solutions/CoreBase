"""Faza 5-6 tests: AYNA E-ENQ, SAF-T XML, DataMatrix, ESG, 1C Migrator, CFO Copilot & GE/UZ/KZ."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import provision_tenant
from corebase.core.middleware import login_rate_limiter
from corebase.localization.registry import list_country_codes
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login(client: AsyncClient, email: str, password: str, slug: str) -> dict[str, str]:
    login_rate_limiter.reset()
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return {"X-CSRF-Token": str(res.json()["csrf_token"])}


@pytest.mark.asyncio
async def test_faza5_6_eenq_saft_tracktrace_esg_1c_copilot_and_regional_packs(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    # 0. Verify regional localization packs (AZ, GE, UZ, KZ) registered cleanly
    assert {"AZ", "GE", "UZ", "KZ"}.issubset(set(list_country_codes()))

    slug = _slug("f56-hub")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza56 Regional MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "accounting": ACCOUNTING_PERMISSIONS,
            "invoicing": INVOICING_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
            "inventory": INVENTORY_PERMISSIONS,
        },
    )
    hdrs = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)
    today = datetime.now(UTC).date()

    # 1. AYNA E-ENQ Transport Waybill + XML export
    wb = await api_client.post(
        "/api/v1/compliance/waybills",
        headers=hdrs,
        json={
            "company_id": cid,
            "dispatch_date": today.isoformat(),
            "driver_name": "Elvin Hasanov",
            "driver_license": "AZE-778899",
            "vehicle_plate": "90-AA-123",
            "origin_address": "Baku Logistics Hub",
            "destination_address": "Ganja Distribution Center",
            "cargo_description": "Packaged Beverages",
            "cargo_weight_kg": "2450.5",
        },
    )
    assert wb.status_code == 201, wb.text
    wb_xml = await api_client.get(f"/api/v1/compliance/waybills/{wb.json()['id']}/eenq.xml")
    assert wb_xml.status_code == 200
    assert b"<eenq" in wb_xml.content
    assert b"90-AA-123" in wb_xml.content

    # 2. DataMatrix Track & Trace lifecycle
    tt = await api_client.post(
        "/api/v1/compliance/track-trace",
        headers=hdrs,
        json={
            "company_id": cid,
            "datamatrix_code": "0104760000123456215ABCDE12345",
            "gtin": "04760000123456",
            "serial": "5ABCDE12345",
            "batch_lot": "B2026-01",
        },
    )
    assert tt.status_code == 201
    tt_up = await api_client.patch(
        f"/api/v1/compliance/track-trace/{tt.json()['id']}/status",
        headers=hdrs,
        json={"status": "sold"},
    )
    assert tt_up.status_code == 200
    assert tt_up.json()["status"] == "sold"

    # 3. ESG Scope 1 & 2 Carbon Footprint Ledger + Summary
    e1 = await api_client.post(
        "/api/v1/compliance/esg-emissions",
        headers=hdrs,
        json={
            "company_id": cid,
            "period_year": 2026,
            "period_month": 5,
            "scope": "scope_1",
            "category": "fuel_diesel",
            "activity_amount": "1000",
        },
    )
    assert e1.status_code == 201
    assert Decimal(e1.json()["co2e_kg"]) == Decimal("2680")

    e2 = await api_client.post(
        "/api/v1/compliance/esg-emissions",
        headers=hdrs,
        json={
            "company_id": cid,
            "period_year": 2026,
            "period_month": 5,
            "scope": "scope_2",
            "category": "electricity_grid",
            "activity_amount": "5000",
        },
    )
    assert e2.status_code == 201
    esg_sum = await api_client.get(f"/api/v1/compliance/esg-summary?company_id={cid}&year=2026")
    assert esg_sum.status_code == 200
    # 2680 + 2100 = 4780 kg = 4.78 tonnes CO2e
    assert Decimal(esg_sum.json()["total_tonnes_co2e"]) == Decimal("4.78")

    # 4. 1C Bulk JSON Migration Importer (idempotent!)
    payload_1c = {
        "company_id": cid,
        "accounts": [
            {"code": "221", "name": "Kassa (1C)", "account_type": "asset"},
            {"code": "601", "name": "Satis (1C)", "account_type": "revenue"},
        ],
        "parties": [{"name": "1C Migrated Client MMC", "tax_id": "1405556661"}],
        "products": [{"sku": "1C-SKU-01", "name": "Imported Item", "unit": "EA"}],
    }
    m1 = await api_client.post("/api/v1/compliance/migrate-1c", headers=hdrs, json=payload_1c)
    assert m1.status_code == 200, m1.text
    assert m1.json()["accounts_imported"] == 2
    assert m1.json()["parties_imported"] == 1
    assert m1.json()["products_imported"] == 1

    # Re-running skips all duplicates cleanly
    m2 = await api_client.post("/api/v1/compliance/migrate-1c", headers=hdrs, json=payload_1c)
    assert m2.json()["accounts_imported"] == 0
    assert m2.json()["accounts_skipped"] == 2

    # 5. SAF-T 2.0 E-Audit XML
    saft = await api_client.get(
        f"/api/v1/compliance/saft.xml?company_id={cid}&date_from=2026-01-01&date_to=2026-12-31"
    )
    assert saft.status_code == 200
    assert b"urn:OECD:StandardAuditFile-Tax:2.00" in saft.content
    assert b"<AccountID>221</AccountID>" in saft.content

    # 6. CFO Copilot: 30/60/90-day Cashflow Forecast & Proactive Risk Alerts
    cop = await api_client.get(f"/api/v1/compliance/cfo-copilot?company_id={cid}")
    assert cop.status_code == 200, cop.text
    assert len(cop.json()["forecast"]) == 3
    alert_codes = {a["code"] for a in cop.json()["alerts"]}
    assert "MICRO_RELIEF_HEADCOUNT" in alert_codes
