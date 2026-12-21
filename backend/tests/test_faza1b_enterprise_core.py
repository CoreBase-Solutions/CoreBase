"""Faza 1B tests: MFA, sessions, reset, yearly numbering, PDF, discounts, AP aging, ATP."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core import auth_service
from corebase.core.bootstrap import provision_tenant
from corebase.core.db import set_tenant_context
from corebase.core.middleware import login_rate_limiter
from corebase.core.models import OutboxEvent
from corebase.core.plugins import get_plugin
from corebase.core.totp import compute_totp
from corebase.modules.crm import CRM_PERMISSIONS
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS
from corebase.modules.sales import SALES_PERMISSIONS


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login_headers(
    client: AsyncClient, email: str, password: str, slug: str, totp_code: str | None = None
) -> dict[str, str]:
    login_rate_limiter.reset()
    body: dict[str, str] = {"email": email, "password": password, "tenant_slug": slug}
    if totp_code is not None:
        body["totp_code"] = totp_code
    res = await client.post("/api/v1/auth/login", json=body)
    assert res.status_code == 200, res.text
    return {"X-CSRF-Token": str(res.json()["csrf_token"])}


@pytest.mark.asyncio
async def test_faza1b_totp_mfa_sessions_password_reset_and_metrics(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f1b-auth")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza1B Auth MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    email = f"admin@{slug}.test"
    hdrs = await _login_headers(api_client, email, "StrongPassword123!", slug)

    # 1. Plugin SDK v1 registers education plugin cleanly
    assert get_plugin("education") is not None

    # 2. Prometheus /metrics returns exposition text for admins
    metrics_res = await api_client.get("/api/v1/metrics")
    assert metrics_res.status_code == 200
    assert "corebase_http_requests_total" in metrics_res.text

    # 3. TOTP MFA setup -> enable -> login requires totp_code -> disable
    setup_res = await api_client.post("/api/v1/auth/mfa/setup", headers=hdrs)
    assert setup_res.status_code == 200
    secret = setup_res.json()["secret"]
    assert "otpauth://totp/" in setup_res.json()["otpauth_uri"]

    bad_en = await api_client.post("/api/v1/auth/mfa/enable", headers=hdrs, json={"code": "000000"})
    assert bad_en.status_code == 422

    code = compute_totp(secret)
    ok_en = await api_client.post("/api/v1/auth/mfa/enable", headers=hdrs, json={"code": code})
    assert ok_en.status_code == 204

    me = await api_client.get("/api/v1/auth/me")
    assert me.json()["totp_enabled"] is True

    # Login without totp_code fails (401); login with valid code succeeds (200)
    login_rate_limiter.reset()
    no_mfa = await api_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!", "tenant_slug": slug},
    )
    assert no_mfa.status_code == 401
    hdrs = await _login_headers(
        api_client, email, "StrongPassword123!", slug, totp_code=compute_totp(secret)
    )

    # Active sessions list + logout-all
    sess_list = await api_client.get("/api/v1/auth/sessions")
    assert sess_list.status_code == 200
    assert len(sess_list.json()) >= 2

    # Disable MFA
    dis = await api_client.post(
        "/api/v1/auth/mfa/disable", headers=hdrs, json={"code": compute_totp(secret)}
    )
    assert dis.status_code == 204

    # Logout-all revokes all sessions
    la = await api_client.post("/api/v1/auth/logout-all", headers=hdrs)
    assert la.status_code == 204
    assert (await api_client.get("/api/v1/auth/me")).status_code == 401

    # 4. Self-service password reset enqueues Outbox email & confirms new password
    raw_token = await auth_service.request_password_reset(db_session, email=email, tenant_slug=slug)
    assert raw_token is not None
    await set_tenant_context(db_session, prov.tenant.id)
    outbox_ev = await db_session.scalar(
        select(OutboxEvent).where(OutboxEvent.event_type == "email.send")
    )
    assert outbox_ev is not None

    confirm = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "BrandNewPassword456!"},
    )
    assert confirm.status_code == 204

    # Reusing token fails (401); logging in with new password succeeds!
    reuse = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "AnotherPassword789!"},
    )
    assert reuse.status_code == 401
    await _login_headers(api_client, email, "BrandNewPassword456!", slug)


@pytest.mark.asyncio
async def test_faza1b_yearly_numbering_pdf_discounts_deal_to_quote_ap_aging_and_atp(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f1b-erp")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza1B ERP MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "crm": CRM_PERMISSIONS,
            "sales": SALES_PERMISSIONS,
            "invoicing": INVOICING_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
            "inventory": INVENTORY_PERMISSIONS,
        },
    )
    hdrs = await _login_headers(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)

    # 1. Yearly resetting numbering -> INV-2026-00001
    yr = datetime.now(UTC).year
    ns = await api_client.put(
        "/api/v1/number-series",
        headers=hdrs,
        json={
            "company_id": cid,
            "doc_type": "INV",
            "prefix": "INV",
            "padding": 5,
            "is_active": True,
            "reset_yearly": True,
        },
    )
    assert ns.status_code == 200
    assert ns.json()["reset_yearly"] is True

    party_id = (
        await api_client.post(
            "/api/v1/parties",
            headers=hdrs,
            json={"name": "Client & Vendor MMC", "is_customer": True, "is_vendor": True},
        )
    ).json()["id"]

    # 2. Invoice with 10% discount -> 1000 * 0.9 = 900 + 18% VAT (162) = 1062.00 + PDF download!
    inv = (
        await api_client.post(
            "/api/v1/invoicing/invoices",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party_id,
                "currency": "AZN",
                "lines": [
                    {
                        "description": "Enterprise License",
                        "quantity": "1",
                        "unit_price": "1000",
                        "discount_percent": "10",
                        "tax_rate": "18",
                    }
                ],
            },
        )
    ).json()
    assert inv["subtotal"] == "900.000000"
    assert inv["tax_total"] == "162.000000"
    assert inv["grand_total"] == "1062.000000"

    iss = await api_client.post(f"/api/v1/invoicing/invoices/{inv['id']}/issue", headers=hdrs)
    assert iss.status_code == 200
    assert iss.json()["invoice_number"] == f"INV-{yr}-00001"

    pdf_res = await api_client.get(f"/api/v1/invoicing/invoices/{inv['id']}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-1.4")

    # 3. Deal -> Quotation + Price Lookup
    price_res = await api_client.post(
        "/api/v1/sales/prices",
        headers=hdrs,
        json={
            "party_id": party_id,
            "item_code": "SKU-VIP",
            "description": "VIP Service",
            "unit": "EA",
            "currency": "AZN",
            "unit_price": "250.00",
        },
    )
    assert price_res.status_code == 201
    lk = await api_client.get(
        "/api/v1/sales/prices/lookup",
        params={"party_id": party_id, "item_code": "SKU-VIP", "currency": "AZN"},
    )
    assert lk.status_code == 200
    assert lk.json()["unit_price"] == "250.000000"

    deal = (
        await api_client.post(
            "/api/v1/crm/deals",
            headers=hdrs,
            json={
                "party_id": party_id,
                "title": "ERP Rollout",
                "amount": "5000",
                "currency": "AZN",
            },
        )
    ).json()
    qt = await api_client.post(
        f"/api/v1/crm/deals/{deal['id']}/create-quotation",
        headers=hdrs,
        json={"company_id": cid, "tax_rate": "18"},
    )
    assert qt.status_code == 201
    assert qt.json()["grand_total"] == "5900.000000"

    # 4. Purchase AP Aging (bill overdue by 20 days -> days_1_30)
    today = datetime.now(UTC).date()
    bill = (
        await api_client.post(
            "/api/v1/purchase/bills",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party_id,
                "currency": "AZN",
                "due_date": (today - timedelta(days=20)).isoformat(),
                "lines": [
                    {
                        "description": "Cloud Servers",
                        "quantity": "1",
                        "unit_price": "400",
                        "discount_percent": "25",
                        "tax_rate": "0",
                    }
                ],
            },
        )
    ).json()
    assert bill["grand_total"] == "300.000000"
    await api_client.post(f"/api/v1/purchase/bills/{bill['id']}/post", headers=hdrs)
    ap_aging = await api_client.get("/api/v1/purchase/aging", params={"company_id": cid})
    assert ap_aging.status_code == 200
    assert ap_aging.json()[0]["days_1_30"] == "300.000000"

    # 5. Stock Reservation (ATP): 10 on hand, reserve 7 -> ATP=3; shipping 4 blocked (409), 3 OK
    wh = (
        await api_client.post(
            "/api/v1/inventory/warehouses",
            headers=hdrs,
            json={"company_id": cid, "code": "ATP", "name": "ATP WH"},
        )
    ).json()["id"]
    prod = (
        await api_client.post(
            "/api/v1/inventory/products",
            headers=hdrs,
            json={"sku": "ATP-1", "name": "Reserved Item", "unit": "EA"},
        )
    ).json()["id"]
    await api_client.post(
        "/api/v1/inventory/receipts",
        headers=hdrs,
        json={"warehouse_id": wh, "lines": [{"product_id": prod, "quantity": "10"}]},
    )
    resv = await api_client.post(
        "/api/v1/inventory/reservations",
        headers=hdrs,
        json={"warehouse_id": wh, "product_id": prod, "quantity_delta": "7", "reason": "SO-1"},
    )
    assert resv.status_code == 200
    assert resv.json()["reserved_quantity"] == "7.000000"
    assert resv.json()["available_to_promise"] == "3.000000"

    too_much = await api_client.post(
        "/api/v1/inventory/shipments",
        headers=hdrs,
        json={"warehouse_id": wh, "lines": [{"product_id": prod, "quantity": "4"}]},
    )
    assert too_much.status_code == 409

    ok_ship = await api_client.post(
        "/api/v1/inventory/shipments",
        headers=hdrs,
        json={"warehouse_id": wh, "lines": [{"product_id": prod, "quantity": "3"}]},
    )
    assert ok_ship.status_code == 201
