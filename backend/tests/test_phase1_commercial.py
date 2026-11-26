"""Phase 1 real PostgreSQL 16 proofs: CRM, Sales, Invoicing, Connector, RLS, standalone."""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.app.main import create_app
from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache
from corebase.core.db import set_tenant_context
from corebase.modules.crm import CRM_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.sales import SALES_PERMISSIONS

ALL_PHASE1_MODULES = {
    "crm": CRM_PERMISSIONS,
    "sales": SALES_PERMISSIONS,
    "invoicing": INVOICING_PERMISSIONS,
}


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login(client: AsyncClient, email: str, password: str, slug: str) -> str:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return str(res.json()["csrf_token"])


@pytest.mark.asyncio
async def test_full_commercial_flow_deal_quote_order_invoice_payment_credit(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("flow")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Baku Trading MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules=ALL_PHASE1_MODULES,
    )
    csrf = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    headers = {"X-CSRF-Token": csrf}

    # 1. Create Customer Party
    party_res = await api_client.post(
        "/api/v1/parties",
        headers=headers,
        json={"name": "Caspian Retail", "code": "CUST-01", "is_customer": True},
    )
    assert party_res.status_code == 201, party_res.text
    party_id = party_res.json()["id"]

    # 2. CRM Deal + Activity
    deal_res = await api_client.post(
        "/api/v1/crm/deals",
        headers=headers,
        json={
            "party_id": party_id,
            "title": "Annual ERP Subscription",
            "stage": "qualified",
            "amount": "1180.00",
            "currency": "AZN",
        },
    )
    assert deal_res.status_code == 201, deal_res.text
    deal_id = deal_res.json()["id"]

    act_res = await api_client.post(
        "/api/v1/crm/activities",
        headers=headers,
        json={
            "party_id": party_id,
            "deal_id": deal_id,
            "kind": "call",
            "summary": "Confirmed 18% VAT pricing",
        },
    )
    assert act_res.status_code == 201

    # 3. Sales Price List + Quotation (with idempotency retry + optimistic edit)
    price_res = await api_client.post(
        "/api/v1/sales/prices",
        headers=headers,
        json={
            "party_id": party_id,
            "item_code": "LIC-PRO",
            "description": "CoreBase Pro License",
            "unit": "SEAT",
            "currency": "AZN",
            "unit_price": "100.00",
        },
    )
    assert price_res.status_code == 201

    quote_body = {
        "company_id": str(prov.company.id),
        "party_id": party_id,
        "currency": "AZN",
        "idempotency_key": "qt-key-1",
        "lines": [
            {
                "item_code": "LIC-PRO",
                "description": "CoreBase Pro License",
                "unit": "SEAT",
                "quantity": "10",
                "unit_price": "100.00",
                "tax_rate": "18",
            }
        ],
    }
    q1 = await api_client.post("/api/v1/sales/quotations", headers=headers, json=quote_body)
    q2 = await api_client.post("/api/v1/sales/quotations", headers=headers, json=quote_body)
    assert q1.status_code == 201 and q2.status_code == 201
    assert q1.json()["id"] == q2.json()["id"]
    assert q1.json()["reference"] == "QT-00001"
    assert q1.json()["subtotal"] == "1000.000000"
    assert q1.json()["tax_total"] == "180.000000"
    assert q1.json()["grand_total"] == "1180.000000"
    quote_id = q1.json()["id"]

    # Stale version edit rejected with 409
    upd_ok = await api_client.patch(
        f"/api/v1/sales/quotations/{quote_id}",
        headers=headers,
        json={"version": 1, "notes": "Net 14"},
    )
    assert upd_ok.status_code == 200
    upd_stale = await api_client.patch(
        f"/api/v1/sales/quotations/{quote_id}",
        headers=headers,
        json={"version": 1, "notes": "Stale"},
    )
    assert upd_stale.status_code == 409

    # 4. Convert Quotation -> Sales Order (idempotent) + Confirm
    o1 = await api_client.post(f"/api/v1/sales/quotations/{quote_id}/convert", headers=headers)
    o2 = await api_client.post(f"/api/v1/sales/quotations/{quote_id}/convert", headers=headers)
    assert o1.status_code == 201 and o2.status_code == 201
    assert o1.json()["id"] == o2.json()["id"]
    order_id = o1.json()["id"]

    # Unconfirmed order cannot be invoiced yet
    early_inv = await api_client.post(
        f"/api/v1/sales/orders/{order_id}/create-invoice", headers=headers
    )
    assert early_inv.status_code == 409

    conf = await api_client.post(f"/api/v1/sales/orders/{order_id}/confirm", headers=headers)
    assert conf.status_code == 200
    assert conf.json()["order_number"] == "SO-00001"
    assert conf.json()["status"] == "confirmed"

    # 5. Optional Connector: Create Draft Invoice from Confirmed Order (idempotent!)
    inv1 = await api_client.post(f"/api/v1/sales/orders/{order_id}/create-invoice", headers=headers)
    inv2 = await api_client.post(f"/api/v1/sales/orders/{order_id}/create-invoice", headers=headers)
    assert inv1.status_code == 201 and inv2.status_code == 201
    assert inv1.json()["id"] == inv2.json()["id"]
    assert inv1.json()["source_ref"] == "SO-00001"
    assert inv1.json()["grand_total"] == "1180.000000"
    invoice_id = inv1.json()["id"]

    # 6. Issue Invoice -> immutable once issued
    issued = await api_client.post(
        f"/api/v1/invoicing/invoices/{invoice_id}/issue", headers=headers
    )
    assert issued.status_code == 200
    assert issued.json()["invoice_number"] == "INV-00001"
    assert issued.json()["status"] == "issued"
    assert issued.json()["amount_due"] == "1180.000000"

    edit_issued = await api_client.patch(
        f"/api/v1/invoicing/invoices/{invoice_id}",
        headers=headers,
        json={"version": issued.json()["version"], "notes": "Illegal edit"},
    )
    assert edit_issued.status_code == 409

    # 7. Partial payment + overpayment rejection + idempotent retry + final payment
    p1 = await api_client.post(
        f"/api/v1/invoicing/invoices/{invoice_id}/payments",
        headers=headers,
        json={
            "payment_date": "2026-11-26",
            "amount": "500.00",
            "method": "bank_transfer",
            "reference": "TXN-1",
            "idempotency_key": "pay-1",
        },
    )
    assert p1.status_code == 201
    payment_id = p1.json()["id"]

    # Retry with same idempotency key does NOT double-count payment
    p1_retry = await api_client.post(
        f"/api/v1/invoicing/invoices/{invoice_id}/payments",
        headers=headers,
        json={
            "payment_date": "2026-11-26",
            "amount": "500.00",
            "method": "bank_transfer",
            "idempotency_key": "pay-1",
        },
    )
    assert p1_retry.status_code == 201
    assert p1_retry.json()["id"] == payment_id

    # Overpayment rejected cleanly (remaining is 680.00)
    overpay = await api_client.post(
        f"/api/v1/invoicing/invoices/{invoice_id}/payments",
        headers=headers,
        json={"payment_date": "2026-11-26", "amount": "700.00", "method": "cash"},
    )
    assert overpay.status_code == 409

    # Unpaid summary reflects exact 680.000000 AZN due
    summary = await api_client.get("/api/v1/invoicing/summary")
    assert summary.status_code == 200
    assert summary.json() == [
        {
            "currency": "AZN",
            "open_count": 1,
            "overdue_count": 0,
            "total_due": "680.000000",
            "overdue_due": "0.000000",
        }
    ]

    # Payments table is append-only in PostgreSQL (UPDATE/DELETE revoked)
    await set_tenant_context(db_session, prov.tenant.id)
    with pytest.raises(ProgrammingError):
        await db_session.execute(
            text("DELETE FROM invoicing_payments WHERE id = :id"),
            {"id": uuid.UUID(payment_id)},
        )
    await db_session.rollback()

    # Final payment settles invoice completely
    p2 = await api_client.post(
        f"/api/v1/invoicing/invoices/{invoice_id}/payments",
        headers=headers,
        json={"payment_date": "2026-11-26", "amount": "680.00", "method": "bank_transfer"},
    )
    assert p2.status_code == 201
    final_inv = await api_client.get(f"/api/v1/invoicing/invoices/{invoice_id}")
    assert final_inv.json()["status"] == "paid"
    assert final_inv.json()["amount_due"] == "0.000000"

    # 8. Issue Credit Note against paid invoice
    cn = await api_client.post(
        f"/api/v1/invoicing/invoices/{invoice_id}/credit-note", headers=headers
    )
    assert cn.status_code == 201
    assert cn.json()["doc_type"] == "credit_note"
    assert cn.json()["invoice_number"] == "CN-00001"
    assert cn.json()["credited_invoice_id"] == invoice_id


@pytest.mark.asyncio
async def test_standalone_invoicing_and_cross_tenant_isolation(
    db_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slug_a, slug_b = _slug("inv-only"), _slug("other-t")

    # Tenant A enables ONLY invoicing (no CRM, no Sales)
    prov_a = await provision_tenant(
        db_session,
        slug=slug_a,
        tenant_name="Standalone Invoicing MMC",
        admin_email=f"admin@{slug_a}.test",
        admin_password="StrongPassword123!",
        enable_modules={"invoicing": INVOICING_PERMISSIONS},
    )
    # Tenant B enables everything
    await provision_tenant(
        db_session,
        slug=slug_b,
        tenant_name="Other Tenant MMC",
        admin_email=f"admin@{slug_b}.test",
        admin_password="StrongPassword123!",
        enable_modules=ALL_PHASE1_MODULES,
    )

    csrf_a = await _login(api_client, f"admin@{slug_a}.test", "StrongPassword123!", slug_a)
    headers_a = {"X-CSRF-Token": csrf_a}

    # CRM and Sales are denied (403) because Tenant A did not enable them
    assert (await api_client.get("/api/v1/crm/deals")).status_code == 403
    assert (await api_client.get("/api/v1/sales/orders")).status_code == 403

    # Standalone Invoicing works completely without CRM or Sales
    party = await api_client.post(
        "/api/v1/parties",
        headers=headers_a,
        json={"name": "Direct Client", "is_customer": True},
    )
    inv = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=headers_a,
        json={
            "company_id": str(prov_a.company.id),
            "party_id": party.json()["id"],
            "currency": "USD",
            "lines": [{"description": "Consulting", "quantity": "2", "unit_price": "150.00"}],
        },
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]

    # Tenant B cannot see Tenant A's invoice (RLS fail-closed)
    app_b = create_app()
    async with AsyncClient(transport=ASGITransport(app=app_b), base_url="http://testserver") as cb:
        await _login(cb, f"admin@{slug_b}.test", "StrongPassword123!", slug_b)
        assert (await cb.get(f"/api/v1/invoicing/invoices/{inv_id}")).status_code == 404
        assert (await cb.get("/api/v1/invoicing/invoices")).json()["total"] == 0

    # Deployment with COREBASE_MODULES=["sales"] mounts ONLY sales (no CRM/Invoicing/Connector)
    monkeypatch.setenv("COREBASE_MODULES", '["sales"]')
    clear_settings_cache()
    sales_only_app = create_app()
    paths = set(sales_only_app.openapi()["paths"].keys())
    assert "/api/v1/sales/orders" in paths
    assert "/api/v1/crm/deals" not in paths
    assert "/api/v1/invoicing/invoices" not in paths
    assert "/api/v1/sales/orders/{order_id}/create-invoice" not in paths
