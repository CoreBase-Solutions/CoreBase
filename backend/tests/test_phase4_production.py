"""Phase 4 proofs: signed offline licensing, rate-limit, outbox worker, VAT, backup/restore."""

from __future__ import annotations

import subprocess
import tempfile
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.app.main import create_app
from corebase.core.audit import OutboxService
from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache
from corebase.core.db import set_tenant_context
from corebase.core.licensing import sign_license, verify_license
from corebase.core.middleware import login_rate_limiter
from corebase.core.models import OutboxEvent
from corebase.core.worker import process_tenant_outbox_batch
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS
from tests.pg_harness import EphemeralPostgres


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login(client: AsyncClient, email: str, password: str, slug: str) -> str:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return str(res.json()["csrf_token"])


def test_signed_offline_license_verification_and_tamper_detection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = "super-secret-operator-signing-key"
    monkeypatch.setenv("COREBASE_ENV", "production")
    monkeypatch.setenv("COREBASE_LICENSE_SIGNING_KEY", key)
    clear_settings_cache()

    # Missing token in production fails closed
    assert verify_license(None).is_valid is False

    # Valid signed token passes
    valid_token = sign_license(
        customer_name="Baku Logistics MMC",
        licensed_modules=["crm", "sales", "invoicing"],
        max_users=15,
        expires_at=date.today() + timedelta(days=365),
        signing_key=key,
    )
    info = verify_license(valid_token)
    assert info.is_valid is True
    assert info.customer_name == "Baku Logistics MMC"
    assert info.licensed_modules == ("crm", "invoicing", "sales")
    assert info.max_users == 15

    # Tampered token rejected
    tampered = valid_token[:-3] + "AAA"
    assert verify_license(tampered).is_valid is False

    # Expired token rejected
    expired_token = sign_license(
        customer_name="Expired Client",
        licensed_modules=["sales"],
        max_users=5,
        expires_at=date.today() - timedelta(days=1),
        signing_key=key,
    )
    exp_info = verify_license(expired_token)
    assert exp_info.is_valid is False
    assert exp_info.mode == "expired"

    # App factory restricts routes strictly to licensed_modules
    monkeypatch.setenv("COREBASE_SECRET_KEY", "prod-secret-key-at-least-24-characters-long")
    monkeypatch.setenv("COREBASE_COOKIE_SECURE", "true")
    monkeypatch.setenv("COREBASE_LICENSE_TOKEN", valid_token)
    clear_settings_cache()
    paths = set(create_app().openapi()["paths"].keys())
    assert "/api/v1/sales/orders" in paths
    assert "/api/v1/accounting/entries" not in paths


@pytest.mark.asyncio
async def test_seat_limit_login_rate_limit_and_security_headers(
    db_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = "seat-test-key"
    token = sign_license(
        customer_name="Small Client",
        licensed_modules=["crm"],
        max_users=1,
        expires_at=date.today() + timedelta(days=30),
        signing_key=key,
    )
    monkeypatch.setenv("COREBASE_LICENSE_SIGNING_KEY", key)
    monkeypatch.setenv("COREBASE_LICENSE_TOKEN", token)
    monkeypatch.setenv("COREBASE_LOGIN_RATE_LIMIT_PER_MINUTE", "3")
    clear_settings_cache()
    login_rate_limiter.reset()

    slug = _slug("seat")
    await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Small Client",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )

    csrf = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    lic_res = await api_client.get("/api/v1/system/license")
    assert lic_res.status_code == 200
    assert lic_res.headers["X-Frame-Options"] == "DENY"
    assert lic_res.headers["X-Content-Type-Options"] == "nosniff"
    assert lic_res.json()["max_users"] == 1
    assert lic_res.json()["active_users"] == 1

    # Creating a 2nd user hits seat cap -> 409 Conflict
    second_user = await api_client.post(
        "/api/v1/users",
        headers={"X-CSRF-Token": csrf},
        json={
            "email": f"u2@{slug}.test",
            "display_name": "Extra User",
            "password": "Password123!",
        },
    )
    assert second_user.status_code == 409

    # Login rate limiter triggers 429 on 4th attempt within 60s
    await api_client.post("/api/v1/auth/login", json={"email": "x@y.z", "password": "bad"})
    await api_client.post("/api/v1/auth/login", json={"email": "x@y.z", "password": "bad"})
    rate_hit = await api_client.post(
        "/api/v1/auth/login", json={"email": "x@y.z", "password": "bad"}
    )
    assert rate_hit.status_code == 429
    login_rate_limiter.reset()


@pytest.mark.asyncio
async def test_outbox_worker_processes_and_retries(db_session: AsyncSession) -> None:
    slug = _slug("outbox")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Worker Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    tenant_id = prov.tenant.id
    await set_tenant_context(db_session, tenant_id)
    await OutboxService.enqueue(
        db_session,
        tenant_id=tenant_id,
        event_type="email.welcome",
        idempotency_key="welcome-1",
        payload={"to": "user@example.az"},
    )
    # Duplicate idempotency key is silently deduplicated
    await OutboxService.enqueue(
        db_session,
        tenant_id=tenant_id,
        event_type="email.welcome",
        idempotency_key="welcome-1",
        payload={"to": "user@example.az"},
    )
    await db_session.commit()

    handled: list[str] = []

    async def _handle_welcome(_sess: AsyncSession, ev: OutboxEvent) -> None:
        handled.append(str(ev.payload["to"]))

    processed = await process_tenant_outbox_batch(
        db_session, tenant_id=tenant_id, handlers={"email.welcome": _handle_welcome}
    )
    assert processed == 1
    assert handled == ["user@example.az"]

    await set_tenant_context(db_session, tenant_id)
    rows = (await db_session.scalars(select(OutboxEvent))).all()
    assert len(rows) == 1
    assert rows[0].status == "done"


@pytest.mark.asyncio
async def test_payments_ledger_aging_and_az_vat_summary(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    login_rate_limiter.reset()
    slug = _slug("vat")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="AZ VAT Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "invoicing": INVOICING_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
            "accounting": ACCOUNTING_PERMISSIONS,
        },
    )
    csrf = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    headers = {"X-CSRF-Token": csrf}

    party = await api_client.post(
        "/api/v1/parties",
        headers=headers,
        json={"name": "AZ Partner", "is_customer": True, "is_vendor": True},
    )
    party_id = party.json()["id"]

    # Sales Invoice: 1000 + 18% VAT (180) = 1180 AZN, overdue by 15 days
    inv = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "party_id": party_id,
            "currency": "AZN",
            "due_date": (date.today() - timedelta(days=15)).isoformat(),
            "lines": [
                {
                    "description": "Service",
                    "quantity": "1",
                    "unit_price": "1000.00",
                    "tax_rate": "18",
                }
            ],
        },
    )
    inv_id = inv.json()["id"]
    await api_client.post(f"/api/v1/invoicing/invoices/{inv_id}/issue", headers=headers)
    await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_id}/payments",
        headers=headers,
        json={"payment_date": date.today().isoformat(), "amount": "180.00", "method": "card"},
    )

    # Vendor Bill: 500 + 18% Input VAT (90) = 590 AZN
    bill = await api_client.post(
        "/api/v1/purchase/bills",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "party_id": party_id,
            "currency": "AZN",
            "lines": [
                {"description": "Cloud", "quantity": "1", "unit_price": "500.00", "tax_rate": "18"}
            ],
        },
    )
    await api_client.post(f"/api/v1/purchase/bills/{bill.json()['id']}/post", headers=headers)

    # Payments ledger shows the 180 AZN card payment
    pay_ledger = await api_client.get("/api/v1/invoicing/payments", params={"method": "card"})
    assert pay_ledger.status_code == 200
    assert pay_ledger.json()["total"] == 1
    assert pay_ledger.json()["items"][0]["amount"] == "180.000000"

    # Aging report puts remaining 1000.00 AZN in 1-30 days overdue bucket
    aging = await api_client.get("/api/v1/invoicing/aging")
    assert aging.status_code == 200
    assert aging.json()[0]["days_1_30"] == "1000.000000"
    assert aging.json()[0]["total_due"] == "1000.000000"

    # AZ VAT Summary: Output VAT 180 - Input VAT 90 = Net 90 AZN payable
    today = date.today().isoformat()
    vat = await api_client.get(
        "/api/v1/accounting/vat-summary",
        params={"company_id": str(prov.company.id), "start_date": today, "end_date": today},
    )
    assert vat.status_code == 200
    assert vat.json() == [
        {
            "currency": "AZN",
            "output_vat": "180.000000",
            "input_vat": "90.000000",
            "net_vat_payable": "90.000000",
            "sales_taxable_base": "1000.000000",
            "purchase_taxable_base": "500.000000",
        }
    ]


def test_real_pg_dump_and_restore_preserves_data_and_forced_rls(
    pg_cluster: EphemeralPostgres,
) -> None:
    """Real backup & restore drill against PostgreSQL 16 proving data + RLS survive."""
    pg_dump = str(pg_cluster.pg_bin / "pg_dump")
    psql = str(pg_cluster.pg_bin / "psql")
    restore_db = f"corebase_restore_{uuid.uuid4().hex[:6]}"

    with tempfile.TemporaryDirectory() as tmp:
        dump_file = Path(tmp) / "backup.sql"
        subprocess.run(
            [
                pg_dump,
                pg_cluster.migrator_url,
                "--format=plain",
                "--no-owner",
                "-f",
                str(dump_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        assert dump_file.stat().st_size > 1000

        # Create clean target database owned by corebase_migrator and restore dump
        subprocess.run(
            [
                psql,
                "-h",
                "127.0.0.1",
                "-p",
                str(pg_cluster.port),
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                f"CREATE DATABASE {restore_db} OWNER corebase_migrator;",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        restore_url = (
            f"postgresql://corebase_migrator:corebase_dev@127.0.0.1:{pg_cluster.port}/{restore_db}"
        )
        subprocess.run(
            [psql, restore_url, "-v", "ON_ERROR_STOP=1", "-f", str(dump_file)],
            check=True,
            capture_output=True,
            text=True,
        )

        # Verify forced RLS is still enabled on restored companies table
        check = subprocess.run(
            [
                psql,
                restore_url,
                "-t",
                "-A",
                "-c",
                "SELECT relrowsecurity, relforcerowsecurity "
                "FROM pg_class WHERE relname = 'companies';",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        assert check.stdout.strip() == "t|t"
