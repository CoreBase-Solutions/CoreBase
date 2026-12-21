"""Faza 1A regression tests: AVCO/FIFO costing, Auto-GL engine, IAS 21 FX & Year-End Close."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import provision_tenant
from corebase.core.db import set_tenant_context
from corebase.core.middleware import login_rate_limiter
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.invoicing.models import Invoice
from corebase.modules.purchase import PURCHASE_PERMISSIONS
from corebase.modules.sales import SALES_PERMISSIONS


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login_headers(
    client: AsyncClient, email: str, password: str, slug: str
) -> dict[str, str]:
    login_rate_limiter.reset()
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return {"X-CSRF-Token": str(res.json()["csrf_token"])}


@pytest.mark.asyncio
async def test_faza1_avco_and_fifo_inventory_costing_and_valuation(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f1-cost")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza1 Costing MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"inventory": INVENTORY_PERMISSIONS},
    )
    hdrs = await _login_headers(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)

    # Create category + two warehouses
    cat = await api_client.post(
        "/api/v1/inventory/categories",
        headers=hdrs,
        json={"code": "ELEC", "name": "Electronics"},
    )
    assert cat.status_code == 201
    cat_id = cat.json()["id"]

    wh1 = (
        await api_client.post(
            "/api/v1/inventory/warehouses",
            headers=hdrs,
            json={"company_id": cid, "code": "WH-1", "name": "Main Warehouse"},
        )
    ).json()["id"]
    wh2 = (
        await api_client.post(
            "/api/v1/inventory/warehouses",
            headers=hdrs,
            json={"company_id": cid, "code": "WH-2", "name": "Branch Warehouse"},
        )
    ).json()["id"]

    # 1. AVCO Product: 10 @ 10.00 + 10 @ 20.00 -> avg 15.00; ship 6 -> COGS 90.00, rem 210.00
    p_avco = (
        await api_client.post(
            "/api/v1/inventory/products",
            headers=hdrs,
            json={
                "sku": "AVCO-1",
                "name": "AVCO Item",
                "unit": "EA",
                "product_type": "storable",
                "category_id": cat_id,
                "barcode": "4760000000011",
                "valuation_method": "avco",
            },
        )
    ).json()["id"]

    r1 = await api_client.post(
        "/api/v1/inventory/receipts",
        headers=hdrs,
        json={
            "warehouse_id": wh1,
            "lines": [{"product_id": p_avco, "quantity": "10", "unit_cost": "10.00"}],
        },
    )
    assert r1.status_code == 201
    assert r1.json()["entries"][0]["total_cost"] == "100.000000"

    r2 = await api_client.post(
        "/api/v1/inventory/receipts",
        headers=hdrs,
        json={
            "warehouse_id": wh1,
            "lines": [{"product_id": p_avco, "quantity": "10", "unit_cost": "20.00"}],
        },
    )
    assert r2.status_code == 201
    assert r2.json()["entries"][0]["balance_value_after"] == "300.000000"

    shp_avco = await api_client.post(
        "/api/v1/inventory/shipments",
        headers=hdrs,
        json={"warehouse_id": wh1, "lines": [{"product_id": p_avco, "quantity": "6"}]},
    )
    assert shp_avco.status_code == 201
    e_avco = shp_avco.json()["entries"][0]
    assert e_avco["unit_cost"] == "15.000000"
    assert e_avco["total_cost"] == "-90.000000"
    assert e_avco["balance_value_after"] == "210.000000"

    # 2. FIFO: 5 @ 10 + 5 @ 20 -> ship 7 -> COGS = 5*10 + 2*20 = 90.00, rem 3 @ 20 = 60.00
    p_fifo = (
        await api_client.post(
            "/api/v1/inventory/products",
            headers=hdrs,
            json={
                "sku": "FIFO-1",
                "name": "FIFO Item",
                "unit": "EA",
                "valuation_method": "fifo",
            },
        )
    ).json()["id"]

    await api_client.post(
        "/api/v1/inventory/receipts",
        headers=hdrs,
        json={
            "warehouse_id": wh1,
            "lines": [{"product_id": p_fifo, "quantity": "5", "unit_cost": "10.00"}],
        },
    )
    await api_client.post(
        "/api/v1/inventory/receipts",
        headers=hdrs,
        json={
            "warehouse_id": wh1,
            "lines": [{"product_id": p_fifo, "quantity": "5", "unit_cost": "20.00"}],
        },
    )
    shp_fifo = await api_client.post(
        "/api/v1/inventory/shipments",
        headers=hdrs,
        json={"warehouse_id": wh1, "lines": [{"product_id": p_fifo, "quantity": "7"}]},
    )
    assert shp_fifo.status_code == 201
    e_fifo = shp_fifo.json()["entries"][0]
    assert e_fifo["total_cost"] == "-90.000000"
    assert e_fifo["balance_value_after"] == "60.000000"

    # Transfer 2 FIFO units from WH-1 to WH-2 -> WH-2 gets 2 @ 20.00 = 40.00
    trf = await api_client.post(
        "/api/v1/inventory/transfers",
        headers=hdrs,
        json={
            "from_warehouse_id": wh1,
            "to_warehouse_id": wh2,
            "lines": [{"product_id": p_fifo, "quantity": "2"}],
        },
    )
    assert trf.status_code == 201
    trf_entries = {e["movement_type"]: e for e in trf.json()["entries"]}
    assert trf_entries["transfer_out"]["total_cost"] == "-40.000000"
    assert trf_entries["transfer_in"]["total_cost"] == "40.000000"

    # Valuation Report: AVCO (210) + FIFO WH-1 (20) + FIFO WH-2 (40) = 270.00 AZN
    val_res = await api_client.get("/api/v1/inventory/valuation", params={"company_id": cid})
    assert val_res.status_code == 200
    assert val_res.json()["total_value"] == "270.000000"
    assert len(val_res.json()["rows"]) == 3


@pytest.mark.asyncio
async def test_faza1_auto_gl_posting_and_realized_fx_gain_loss(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f1-autogl")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza1 AutoGL MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "invoicing": INVOICING_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
            "sales": SALES_PERMISSIONS,
            "inventory": INVENTORY_PERMISSIONS,
            "accounting": ACCOUNTING_PERMISSIONS,
        },
    )
    hdrs = await _login_headers(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)

    # Disable four-eyes so Auto-GL can auto-post immediately
    upd = await api_client.patch(
        f"/api/v1/companies/{cid}",
        headers=hdrs,
        json={"require_four_eyes": False, "version": prov.company.version},
    )
    assert upd.status_code == 200

    today = datetime.now(UTC).date()
    inv_date = today - timedelta(days=5)

    # Seed AZ CoA, open fiscal period, create General journal, auto-configure Auto-GL
    coa = await api_client.post(f"/api/v1/accounting/companies/{cid}/seed-coa", headers=hdrs)
    assert coa.status_code == 201
    # Ensure 611 (FX Gain) and 731 (FX Loss) exist
    await api_client.post(
        "/api/v1/accounting/accounts",
        headers=hdrs,
        json={"company_id": cid, "code": "611", "name": "FX Gain", "account_type": "revenue"},
    )
    await api_client.post(
        "/api/v1/accounting/accounts",
        headers=hdrs,
        json={"company_id": cid, "code": "731", "name": "FX Loss", "account_type": "expense"},
    )
    await api_client.post(
        "/api/v1/accounting/periods",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": f"FY-{today.year}",
            "start_date": date(today.year - 1, 1, 1).isoformat(),
            "end_date": date(today.year, 12, 31).isoformat(),
        },
    )
    await api_client.post(
        "/api/v1/accounting/journals",
        headers=hdrs,
        json={"company_id": cid, "code": "GEN", "name": "General", "journal_type": "general"},
    )
    cfg = await api_client.post(
        "/api/v1/accounting/defaults/auto-configure",
        headers=hdrs,
        params={"company_id": cid, "auto_post_enabled": "true", "auto_post_mode": "posted"},
    )
    assert cfg.status_code == 200, cfg.text
    assert cfg.json()["auto_post_enabled"] is True
    assert cfg.json()["ar_account_id"] is not None
    assert cfg.json()["cogs_account_id"] is not None

    # Save USD FX rates: 1.70 on inv_date, 1.75 on today
    for rdate, val in ((inv_date, "1.70"), (today, "1.75")):
        fx = await api_client.put(
            "/api/v1/accounting/fx-rates",
            headers=hdrs,
            json={
                "rate_date": rdate.isoformat(),
                "currency_code": "USD",
                "nominal": 1,
                "value_azn": val,
            },
        )
        assert fx.status_code == 200

    party_id = (
        await api_client.post(
            "/api/v1/parties",
            headers=hdrs,
            json={"name": "Global Client", "is_customer": True, "is_vendor": True},
        )
    ).json()["id"]

    # 1. USD Invoice (100 USD) issued -> Auto-GL posts 175 AZN (today rate); backdate to inv_date
    #    First set today rate = 1.70 during issuance, then update today rate = 1.75 before payment!
    await api_client.put(
        "/api/v1/accounting/fx-rates",
        headers=hdrs,
        json={
            "rate_date": today.isoformat(),
            "currency_code": "USD",
            "nominal": 1,
            "value_azn": "1.70",
        },
    )
    inv = (
        await api_client.post(
            "/api/v1/invoicing/invoices",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party_id,
                "currency": "USD",
                "lines": [
                    {
                        "description": "Export SaaS",
                        "quantity": "1",
                        "unit_price": "100",
                        "tax_rate": "0",
                    }
                ],
            },
        )
    ).json()
    iss = await api_client.post(f"/api/v1/invoicing/invoices/{inv['id']}/issue", headers=hdrs)
    assert iss.status_code == 200

    # Backdate invoice issue_date to inv_date (1.70) and set payment date today to 1.75
    await set_tenant_context(db_session, prov.tenant.id)
    inv_row = await db_session.get(Invoice, uuid.UUID(inv["id"]))
    assert inv_row is not None
    inv_row.issue_date = inv_date
    await db_session.commit()

    await api_client.put(
        "/api/v1/accounting/fx-rates",
        headers=hdrs,
        json={
            "rate_date": today.isoformat(),
            "currency_code": "USD",
            "nominal": 1,
            "value_azn": "1.75",
        },
    )

    # Record 100 USD payment on today -> Auto-GL posts Dr Bank 175, Cr AR 170, Cr FX Gain 5!
    pay = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv['id']}/payments",
        headers=hdrs,
        json={"payment_date": today.isoformat(), "amount": "100", "method": "bank_transfer"},
    )
    assert pay.status_code == 201

    # 2. Stock receipt (10 @ 10 = 100 AZN) & shipment (4 -> COGS 40 AZN) -> Auto-GL posts both!
    wh = (
        await api_client.post(
            "/api/v1/inventory/warehouses",
            headers=hdrs,
            json={"company_id": cid, "code": "MAIN", "name": "Main"},
        )
    ).json()["id"]
    prod = (
        await api_client.post(
            "/api/v1/inventory/products",
            headers=hdrs,
            json={"sku": "ITEM-1", "name": "Widget", "unit": "EA"},
        )
    ).json()["id"]
    await api_client.post(
        "/api/v1/inventory/receipts",
        headers=hdrs,
        json={
            "warehouse_id": wh,
            "lines": [{"product_id": prod, "quantity": "10", "unit_cost": "10"}],
        },
    )
    await api_client.post(
        "/api/v1/inventory/shipments",
        headers=hdrs,
        json={"warehouse_id": wh, "lines": [{"product_id": prod, "quantity": "4"}]},
    )

    # Verify Financial Statements in AZN include USD invoice (170), Realized FX Gain (5), COGS (40)
    fs = (
        await api_client.get(
            "/api/v1/accounting/financial-statements",
            params={
                "company_id": cid,
                "date_from": date(today.year - 1, 1, 1).isoformat(),
                "date_to": today.isoformat(),
            },
        )
    ).json()
    assert fs["balance_sheet"]["is_balanced"] is True
    # Revenue = 170 (Sales) + 5 (FX Gain) = 175 AZN; Expense = 40 (COGS) -> Net Income = 135 AZN
    assert fs["income_statement"]["total_revenue"] == "175.000000"
    assert fs["income_statement"]["total_expense"] == "40.000000"
    assert fs["income_statement"]["net_income"] == "135.000000"


@pytest.mark.asyncio
async def test_faza1_draft_crud_fx_revaluation_period_guard_and_year_end_close(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f1-close")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza1 Close MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"accounting": ACCOUNTING_PERMISSIONS},
    )
    hdrs = await _login_headers(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)

    await api_client.patch(
        f"/api/v1/companies/{cid}",
        headers=hdrs,
        json={"require_four_eyes": False, "version": prov.company.version},
    )
    await api_client.post(f"/api/v1/accounting/companies/{cid}/seed-coa", headers=hdrs)
    # Add 611 FX Gain, 731 FX Loss, 801 Income Summary
    for code, name, atype in (
        ("611", "FX Gain", "revenue"),
        ("731", "FX Loss", "expense"),
        ("801", "Income Summary", "equity"),
    ):
        await api_client.post(
            "/api/v1/accounting/accounts",
            headers=hdrs,
            json={"company_id": cid, "code": code, "name": name, "account_type": atype},
        )
    accts = {
        a["code"]: a["id"]
        for a in (
            await api_client.get("/api/v1/accounting/accounts", params={"company_id": cid})
        ).json()
    }
    j_id = (
        await api_client.post(
            "/api/v1/accounting/journals",
            headers=hdrs,
            json={"company_id": cid, "code": "GEN", "name": "General"},
        )
    ).json()["id"]
    cc = await api_client.post(
        "/api/v1/accounting/cost-centers",
        headers=hdrs,
        json={"company_id": cid, "code": "HQ", "name": "Headquarters"},
    )
    assert cc.status_code == 201
    cc_id = cc.json()["id"]

    await api_client.post(
        "/api/v1/accounting/defaults/auto-configure",
        headers=hdrs,
        params={"company_id": cid, "auto_post_enabled": "false"},
    )

    p_res = await api_client.post(
        "/api/v1/accounting/periods",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": "FY-2026",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        },
    )
    period_id = p_res.json()["id"]

    # Upsert USD FX rate: 1.70 on 2026-06-01, 1.80 on 2026-12-31
    await api_client.put(
        "/api/v1/accounting/fx-rates",
        headers=hdrs,
        json={"rate_date": "2026-06-01", "currency_code": "USD", "nominal": 1, "value_azn": "1.70"},
    )
    await api_client.put(
        "/api/v1/accounting/fx-rates",
        headers=hdrs,
        json={"rate_date": "2026-12-31", "currency_code": "USD", "nominal": 1, "value_azn": "1.80"},
    )

    # Create USD draft entry (100 USD @ 1.70 = 170 AZN), test GET/PATCH/DELETE
    je = (
        await api_client.post(
            "/api/v1/accounting/entries",
            headers=hdrs,
            json={
                "company_id": cid,
                "journal_id": j_id,
                "entry_date": "2026-06-01",
                "currency": "USD",
                "lines": [
                    {
                        "account_id": accts["223"],
                        "cost_center_id": cc_id,
                        "description": "USD Receipt",
                        "debit": "100",
                        "credit": "0",
                    },
                    {
                        "account_id": accts["601"],
                        "cost_center_id": cc_id,
                        "description": "USD Export Rev",
                        "debit": "0",
                        "credit": "100",
                    },
                ],
            },
        )
    ).json()
    assert je["fx_rate"] == "1.700000"
    assert je["total_base_debit"] == "170.000000"

    got = await api_client.get(f"/api/v1/accounting/entries/{je['id']}")
    assert got.status_code == 200
    patched = await api_client.patch(
        f"/api/v1/accounting/entries/{je['id']}",
        headers=hdrs,
        json={"memo": "Updated draft memo"},
    )
    assert patched.status_code == 200
    assert patched.json()["memo"] == "Updated draft memo"

    # Period close is blocked while draft entry exists -> 409
    close_blocked = await api_client.post(
        f"/api/v1/accounting/periods/{period_id}/close", headers=hdrs
    )
    assert close_blocked.status_code == 409

    # Create a throwaway draft and DELETE it -> 204
    tmp_je = (
        await api_client.post(
            "/api/v1/accounting/entries",
            headers=hdrs,
            json={
                "company_id": cid,
                "journal_id": j_id,
                "entry_date": "2026-06-02",
                "currency": "AZN",
                "lines": [
                    {"account_id": accts["223"], "debit": "10", "credit": "0"},
                    {"account_id": accts["601"], "debit": "0", "credit": "10"},
                ],
            },
        )
    ).json()
    del_res = await api_client.delete(f"/api/v1/accounting/entries/{tmp_je['id']}", headers=hdrs)
    assert del_res.status_code == 204

    # Post the USD entry -> Bank 223 has +100 USD (book 170 AZN)
    assert (
        await api_client.post(f"/api/v1/accounting/entries/{je['id']}/post", headers=hdrs)
    ).status_code == 200

    # IAS 21 Unrealized FX Revaluation as of 2026-12-31 (@ 1.80) -> +10.00 AZN gain!
    reval = await api_client.post(
        "/api/v1/accounting/fx-revaluation",
        headers=hdrs,
        json={"company_id": cid, "journal_id": j_id, "as_of": "2026-12-31"},
    )
    assert reval.status_code == 201, reval.text
    assert reval.json()["total_base_debit"] == "10.000000"
    assert (
        await api_client.post(f"/api/v1/accounting/entries/{reval.json()['id']}/post", headers=hdrs)
    ).status_code == 200

    # Account activity shows both USD original + AZN base equivalent
    act = await api_client.get(
        f"/api/v1/accounting/accounts/{accts['223']}/activity",
        params={"as_of": "2026-12-31"},
    )
    assert act.status_code == 200
    assert act.json()["total"] == 2
    currencies_seen = {row["currency"] for row in act.json()["items"]}
    assert currencies_seen == {"USD", "AZN"}

    # Year-End Close: closes 601 (170) + 611 (10) = 180 AZN into Retained Earnings (341)
    fy_close = await api_client.post(
        "/api/v1/accounting/close-fiscal-year",
        headers=hdrs,
        json={
            "company_id": cid,
            "journal_id": j_id,
            "date_from": "2026-01-01",
            "date_to": "2026-12-31",
        },
    )
    assert fy_close.status_code == 201, fy_close.text
    assert (
        await api_client.post(
            f"/api/v1/accounting/entries/{fy_close.json()['id']}/post", headers=hdrs
        )
    ).status_code == 200

    # After year-end close: P&L net income is 0, Retained Earnings (341) is 180, BS balanced!
    fs_after = (
        await api_client.get(
            "/api/v1/accounting/financial-statements",
            params={"company_id": cid, "date_from": "2026-01-01", "date_to": "2026-12-31"},
        )
    ).json()
    assert fs_after["balance_sheet"]["is_balanced"] is True
    assert Decimal(fs_after["income_statement"]["net_income"]) == Decimal("0")
    assert fs_after["balance_sheet"]["total_equity"] == "180.000000"
    assert fs_after["balance_sheet"]["total_assets"] == "180.000000"

    # Now closing the fiscal period succeeds (0 open drafts)
    close_ok = await api_client.post(f"/api/v1/accounting/periods/{period_id}/close", headers=hdrs)
    assert close_ok.status_code == 200
    assert close_ok.json()["status"] == "closed"
