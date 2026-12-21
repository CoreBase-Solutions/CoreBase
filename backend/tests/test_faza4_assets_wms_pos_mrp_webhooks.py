"""Faza 4 tests: Fixed Assets Art. 114/IFRS, WMS Lots/Landed Cost, POS/NKA, MRP & Webhooks."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import provision_tenant
from corebase.core.middleware import login_rate_limiter
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.inventory import INVENTORY_PERMISSIONS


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
async def test_faza4_fixed_assets_pos_ekassa_mrp_wms_and_webhooks(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f4-ops")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza4 Enterprise MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "accounting": ACCOUNTING_PERMISSIONS,
            "inventory": INVENTORY_PERMISSIONS,
        },
    )
    hdrs = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)

    # Setup Accounting for Auto-GL Fixed Asset depreciation + Cost Center P&L
    await api_client.patch(
        f"/api/v1/companies/{cid}",
        headers=hdrs,
        json={"require_four_eyes": False, "version": prov.company.version},
    )
    await api_client.post(f"/api/v1/accounting/companies/{cid}/seed-coa", headers=hdrs)
    await api_client.post(
        "/api/v1/accounting/journals",
        headers=hdrs,
        json={"company_id": cid, "code": "GEN", "name": "General", "journal_type": "general"},
    )
    await api_client.post(
        f"/api/v1/accounting/defaults/auto-configure?company_id={cid}&auto_post_enabled=true&auto_post_mode=posted",
        headers=hdrs,
    )
    await api_client.post(
        "/api/v1/accounting/periods",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": "FY-2026",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        },
    )

    # 1. Fixed Assets: Parallel IFRS straight-line & AZ Tax Art. 114 (25% computers) + Auto-GL
    fa = await api_client.post(
        "/api/v1/assets",
        headers=hdrs,
        json={
            "company_id": cid,
            "asset_code": "FA-LAP-01",
            "name": "Engineering Workstation",
            "category": "computers_25",
            "acquisition_date": "2026-01-01",
            "acquisition_cost": "12000",
            "salvage_value": "0",
            "useful_life_months": 60,
        },
    )
    assert fa.status_code == 201, fa.text
    assert Decimal(fa.json()["tax_rate_percent"]) == Decimal("25")

    dep = await api_client.post(
        "/api/v1/assets/depreciation-run",
        headers=hdrs,
        json={"company_id": cid, "year": 2026, "month": 1},
    )
    assert dep.status_code == 201, dep.text
    # IFRS monthly: 12000 / 60 = 200; Tax Art. 114 monthly: 12000 * 25% / 12 = 250
    assert Decimal(dep.json()["total_ifrs_depreciation"]) == Decimal("200")
    assert Decimal(dep.json()["total_tax_depreciation"]) == Decimal("250")

    gl = await api_client.get(
        f"/api/v1/accounting/general-ledger?company_id={cid}&date_from=2026-01-01&date_to=2026-01-31"
    )
    assert {"721", "112"}.issubset({r["code"] for r in gl.json()["rows"]})

    cc_pnl = await api_client.get(
        f"/api/v1/accounting/cost-center-pnl?company_id={cid}&date_from=2026-01-01&date_to=2026-01-31"
    )
    assert cc_pnl.status_code == 200
    assert len(cc_pnl.json()["rows"]) >= 1

    # 2. POS Shift + Split Cash/Card Receipt + NKA Omnitech Fiscalization + Z-Close
    sh = await api_client.post(
        "/api/v1/pos/shifts/open",
        headers=hdrs,
        json={
            "company_id": cid,
            "terminal_code": "KASSA-A",
            "ekassa_driver": "omnitech",
            "opening_cash": "200",
        },
    )
    assert sh.status_code == 201, sh.text
    sh_id = sh.json()["id"]

    rcpt = await api_client.post(
        "/api/v1/pos/receipts",
        headers=hdrs,
        json={
            "shift_id": sh_id,
            "receipt_type": "sale",
            "cash_amount": "50",
            "card_amount": "68",
            "currency": "AZN",
            "items": [
                {"name": "Coffee Pack", "quantity": "2", "unit_price": "59", "vat_rate": "18"}
            ],
        },
    )
    assert rcpt.status_code == 201, rcpt.text
    assert rcpt.json()["fiscal_document_id"].startswith("OMNI-")
    assert "monitoring.e-kassa.gov.az" in rcpt.json()["fiscal_qr_url"]
    assert Decimal(rcpt.json()["vat_amount"]) == Decimal("18")

    cl = await api_client.post(
        f"/api/v1/pos/shifts/{sh_id}/close", headers=hdrs, json={"closing_cash": "250"}
    )
    assert cl.status_code == 200
    assert cl.json()["status"] == "closed"
    assert Decimal(cl.json()["total_card_sales"]) == Decimal("68")

    # 3. WMS Lite (FEFO Lots + Customs YGB Landed Cost) + Light MRP (BOM -> Work Order -> Stock)
    wh = await api_client.post(
        "/api/v1/inventory/warehouses",
        headers=hdrs,
        json={"company_id": cid, "code": "MAIN", "name": "Main Warehouse"},
    )
    assert wh.status_code == 201
    wh_id = wh.json()["id"]

    raw_p = await api_client.post(
        "/api/v1/inventory/products",
        headers=hdrs,
        json={"sku": "RAW-FLOUR", "name": "Flour KG", "unit": "KG"},
    )
    assert raw_p.status_code == 201, raw_p.text
    fg_p = await api_client.post(
        "/api/v1/inventory/products",
        headers=hdrs,
        json={"sku": "FG-BREAD", "name": "Artisan Bread", "unit": "EA"},
    )
    assert fg_p.status_code == 201, fg_p.text
    raw_id = raw_p.json()["id"]
    fg_id = fg_p.json()["id"]

    # Receive 100 KG flour @ 2.00 AZN
    rec_raw = await api_client.post(
        "/api/v1/inventory/receipts",
        headers=hdrs,
        json={
            "warehouse_id": wh_id,
            "lines": [{"product_id": raw_id, "quantity": "100", "unit_cost": "2.00"}],
        },
    )
    assert rec_raw.status_code == 201

    # WMS FEFO Lots
    for lot_no, exp in (("LOT-LATE", "2027-06-01"), ("LOT-SOON", "2026-08-01")):
        lr = await api_client.post(
            "/api/v1/inventory/lots",
            headers=hdrs,
            json={
                "company_id": cid,
                "warehouse_id": wh_id,
                "product_id": raw_id,
                "lot_number": lot_no,
                "bin_location": "A-01-02",
                "expiry_date": exp,
                "quantity_on_hand": "50",
            },
        )
        assert lr.status_code == 201
    lots = await api_client.get(f"/api/v1/inventory/lots?product_id={raw_id}")
    assert lots.json()[0]["lot_number"] == "LOT-SOON"  # FEFO order!

    # Customs YGB Landed Cost allocation
    lc = await api_client.post(
        "/api/v1/inventory/landed-costs",
        headers=hdrs,
        json={
            "company_id": cid,
            "customs_declaration_no": "YGB-2026-9001",
            "allocation_method": "by_value",
            "customs_duty": "100",
            "import_vat": "180",
            "freight_cost": "150",
            "broker_fee": "50",
            "items": [
                {"sku": "IMP-A", "description": "Item A", "quantity": "10", "goods_value": "600"},
                {"sku": "IMP-B", "description": "Item B", "quantity": "20", "goods_value": "400"},
            ],
        },
    )
    assert lc.status_code == 201, lc.text
    # Total landed cost = 300; Item A gets 60% (180 -> 780 total / 10 = 78.00 unit)
    assert Decimal(lc.json()["total_landed_cost"]) == Decimal("300")
    assert Decimal(lc.json()["allocations_json"][0]["landed_unit_cost"]) == Decimal("78")

    # Light MRP: BOM (2 KG Flour -> 1 Bread) -> WO 10 Bread -> 20 KG @ 2 = 40 AZN -> FG @ 4 AZN
    bom = await api_client.post(
        "/api/v1/mrp/boms",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": "BOM-BREAD",
            "name": "Artisan Bread Recipe",
            "finished_product_id": fg_id,
            "output_quantity": "1",
            "lines": [{"component_product_id": raw_id, "quantity": "2", "unit_cost_estimate": "2"}],
        },
    )
    assert bom.status_code == 201
    wo = await api_client.post(
        "/api/v1/mrp/work-orders",
        headers=hdrs,
        json={
            "company_id": cid,
            "bom_id": bom.json()["id"],
            "warehouse_id": wh_id,
            "planned_quantity": "10",
        },
    )
    assert wo.status_code == 201
    comp = await api_client.post(
        f"/api/v1/mrp/work-orders/{wo.json()['id']}/complete", headers=hdrs
    )
    assert comp.status_code == 200, comp.text
    assert comp.json()["status"] == "completed"
    assert Decimal(comp.json()["total_material_cost"]) == Decimal("40")
    assert Decimal(comp.json()["unit_production_cost"]) == Decimal("4")

    # 4. Public API Keys & HMAC-SHA256 Outbound Webhooks
    ak = await api_client.post(
        "/api/v1/core/api-keys",
        headers=hdrs,
        json={"name": "Shopify Sync", "scopes": ["invoicing:read", "inventory:read"]},
    )
    assert ak.status_code == 201
    assert ak.json()["plain_secret"].startswith("cb_live_")

    wh_ep = await api_client.post(
        "/api/v1/core/webhooks",
        headers=hdrs,
        json={
            "name": "Umico Order Hook",
            "url": "https://example.com/webhooks/corebase",
            "event_types": ["invoice.issued"],
        },
    )
    assert wh_ep.status_code == 201
    assert wh_ep.json()["signing_secret"].startswith("whsec_")

    wh_test = await api_client.post(
        f"/api/v1/core/webhooks/{wh_ep.json()['id']}/test", headers=hdrs
    )
    assert wh_test.status_code == 200
    assert wh_test.json()["enqueued"] is True
    assert len(wh_test.json()["signature"]) == 64

    # Dispose asset cleanly
    disp = await api_client.post(f"/api/v1/assets/{fa.json()['id']}/dispose", headers=hdrs)
    assert disp.status_code == 200
    assert disp.json()["status"] == "disposed"
    assert date.fromisoformat(disp.json()["disposal_date"]) is not None
