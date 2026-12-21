"""Phase 5 proofs: prod guards, client provisioning, passwords, audit logs, P&L/BS, 2% tax, xlsx."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, date, datetime, timedelta

import openpyxl
import pytest
from httpx import AsyncClient
from scripts.provision_client import bootstrap_client_server
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.app.main import create_app
from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache, validate_production_settings
from corebase.core.db import set_tenant_context
from corebase.core.licensing import generate_license_keypair, sign_license
from corebase.core.middleware import login_rate_limiter
from corebase.core.models import Party, Role, RoleAssignment, User
from corebase.core.security import hash_password
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.accounting.models import Account, FiscalPeriod, Journal
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login(client: AsyncClient, email: str, password: str, slug: str) -> str:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return str(res.json()["csrf_token"])


def test_production_config_guard_refuses_insecure_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COREBASE_ENV", "production")
    monkeypatch.delenv("COREBASE_SECRET_KEY", raising=False)
    monkeypatch.delenv("COREBASE_LICENSE_SIGNING_KEY", raising=False)
    monkeypatch.delenv("COREBASE_LICENSE_TOKEN", raising=False)
    monkeypatch.setenv("COREBASE_COOKIE_SECURE", "false")
    clear_settings_cache()

    with pytest.raises(RuntimeError, match="Invalid production configuration"):
        validate_production_settings()

    # Valid secrets, DB passwords & HTTPS cookie, but expired license fails create_app()
    priv_key, pub_key = generate_license_keypair()
    expired = sign_license(
        customer_name="Expired MMC",
        licensed_modules=["crm"],
        max_users=5,
        expires_at=datetime.now(UTC).date() - timedelta(days=1),
        private_key=priv_key,
    )
    monkeypatch.setenv("COREBASE_SECRET_KEY", "production-app-secret-key-over-24-chars")
    monkeypatch.setenv("COREBASE_LICENSE_PUBLIC_KEY", pub_key)
    monkeypatch.setenv("COREBASE_COOKIE_SECURE", "true")
    monkeypatch.setenv("COREBASE_LICENSE_TOKEN", expired)
    monkeypatch.setenv(
        "COREBASE_DATABASE_URL",
        "postgresql://corebase_app:StrongProdPass123!@127.0.0.1:5432/corebase",
    )
    monkeypatch.setenv(
        "COREBASE_DATABASE_MIGRATOR_URL",
        "postgresql://corebase_migrator:StrongProdMig123!@127.0.0.1:5432/corebase",
    )
    clear_settings_cache()

    with pytest.raises(RuntimeError, match="Invalid production license"):
        create_app()


@pytest.mark.asyncio
async def test_client_provisioning_cli_bootstraps_clean_az_company(
    db_session: AsyncSession,
) -> None:
    slug = _slug("baku-micro")
    prov = await bootstrap_client_server(
        db_session,
        slug=slug,
        company_name="Baku Micro Trade MMC",
        voen="1401234561",
        tax_regime="simplified",
        legal_address="Nizami kucesi 45, Baki",
        bank_name="Kapital Bank ASC",
        iban="AZ21AIIB38010019441234567890",
        swift="AIIBAZ2X",
        admin_email=f"owner@{slug}.az",
        admin_name="Omar",
        admin_password="StrongPassword123!",
        fiscal_year=2026,
    )
    assert prov.company.tax_id == "1401234561"
    assert prov.company.tax_regime == "simplified"
    assert prov.company.iban == "AZ21AIIB38010019441234567890"

    await set_tenant_context(db_session, prov.tenant.id)
    accts = (await db_session.scalars(select(Account))).all()
    periods = (await db_session.scalars(select(FiscalPeriod))).all()
    journals = (await db_session.scalars(select(Journal))).all()
    parties = (await db_session.scalars(select(Party))).all()
    assert len(accts) >= 60
    assert {"101", "111", "211", "601"}.issubset({a.code for a in accts})
    assert len(periods) == 1 and periods[0].code == "FY-2026"
    assert len(journals) == 4
    assert parties == []  # Clean client server has zero fake demo counterparties


@pytest.mark.asyncio
async def test_password_reset_audit_logs_and_requisites(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    login_rate_limiter.reset()
    slug = _slug("sec")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Sec Corp",
        admin_email=f"admin@{slug}.az",
        admin_password="OldPassword123!",
    )
    csrf = await _login(api_client, f"admin@{slug}.az", "OldPassword123!", slug)
    headers = {"X-CSRF-Token": csrf}

    # Update company with bank requisites and VAT regime
    upd = await api_client.patch(
        f"/api/v1/companies/{prov.company.id}",
        headers=headers,
        json={
            "version": 1,
            "tax_id": "1700987651",
            "tax_regime": "vat",
            "legal_address": "28 May, Baki",
            "bank_name": "ABB",
            "iban": "AZ00IBAZ00000000000000000001",
            "swift": "IBAZAZ2X",
        },
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["iban"] == "AZ00IBAZ00000000000000000001"
    assert upd.json()["tax_regime"] == "vat"

    # Create a staff user and reset their password as admin
    u_res = await api_client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "email": f"staff@{slug}.az",
            "display_name": "Staff",
            "password": "InitialPassword123!",
        },
    )
    assert u_res.status_code == 201
    staff_id = u_res.json()["id"]

    rst = await api_client.post(
        f"/api/v1/users/{staff_id}/reset-password",
        headers=headers,
        json={"new_password": "ResetPassword999!"},
    )
    assert rst.status_code == 204

    # Audit log viewer returns the company update and password reset events
    audit_res = await api_client.get(
        "/api/v1/audit-logs", params={"action": "password_reset", "limit": 10}
    )
    assert audit_res.status_code == 200
    assert audit_res.json()["total"] == 1
    assert audit_res.json()["items"][0]["action"] == "core.user.password_reset"

    # Staff can sign in with reset password (not old password)
    bad = await api_client.post(
        "/api/v1/auth/login",
        json={"email": f"staff@{slug}.az", "password": "InitialPassword123!", "tenant_slug": slug},
    )
    assert bad.status_code == 401
    ok = await api_client.post(
        "/api/v1/auth/login",
        json={"email": f"staff@{slug}.az", "password": "ResetPassword999!", "tenant_slug": slug},
    )
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_financial_statements_simplified_tax_and_excel_exports(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    login_rate_limiter.reset()
    slug = _slug("fin")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Micro MMC",
        admin_email=f"admin@{slug}.az",
        admin_password="AdminPassword123!",
        enable_modules={
            "invoicing": INVOICING_PERMISSIONS,
            "inventory": INVENTORY_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
            "accounting": ACCOUNTING_PERMISSIONS,
        },
    )
    # Add second reviewer user for four-eyes journal posting
    await set_tenant_context(db_session, prov.tenant.id)
    admin_role = await db_session.scalar(select(Role).where(Role.name == "Tenant Admin"))
    assert admin_role is not None
    reviewer = User(
        tenant_id=prov.tenant.id,
        email=f"rev@{slug}.az",
        display_name="Reviewer",
        password_hash=hash_password("Reviewer123!"),
    )
    db_session.add(reviewer)
    await db_session.flush()
    db_session.add(
        RoleAssignment(
            tenant_id=prov.tenant.id,
            user_id=reviewer.id,
            role_id=admin_role.id,
            scope_type="tenant",
        )
    )
    await db_session.commit()

    csrf = await _login(api_client, f"admin@{slug}.az", "AdminPassword123!", slug)
    headers = {"X-CSRF-Token": csrf}

    # Seed AZ CoA, open fiscal period, and general journal
    coa_res = await api_client.post(
        f"/api/v1/accounting/companies/{prov.company.id}/seed-coa", headers=headers
    )
    assert coa_res.status_code == 201
    accts_by_code = {a["code"]: a["id"] for a in coa_res.json()}

    today = datetime.now(UTC).date()
    await api_client.post(
        "/api/v1/accounting/periods",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "code": f"FY-{today.year}",
            "start_date": date(today.year, 1, 1).isoformat(),
            "end_date": date(today.year, 12, 31).isoformat(),
        },
    )
    j_res = await api_client.post(
        "/api/v1/accounting/journals",
        headers=headers,
        json={"company_id": str(prov.company.id), "code": "GEN", "name": "General"},
    )
    journal_id = j_res.json()["id"]

    # Draft two entries: 1) Revenue 1500 AZN (Dr 223, Cr 601); 2) Rent 400 AZN (Dr 721, Cr 223)
    je1 = await api_client.post(
        "/api/v1/accounting/entries",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "journal_id": journal_id,
            "entry_date": today.isoformat(),
            "currency": "AZN",
            "lines": [
                {"account_id": accts_by_code["223"], "description": "Cash in", "debit": "1500"},
                {"account_id": accts_by_code["601"], "description": "Sales", "credit": "1500"},
            ],
        },
    )
    je2 = await api_client.post(
        "/api/v1/accounting/entries",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "journal_id": journal_id,
            "entry_date": today.isoformat(),
            "currency": "AZN",
            "lines": [
                {"account_id": accts_by_code["721"], "description": "Rent", "debit": "400"},
                {"account_id": accts_by_code["223"], "description": "Cash out", "credit": "400"},
            ],
        },
    )
    assert je1.status_code == 201 and je2.status_code == 201

    # Create an issued invoice (2000 AZN) to test Simplified Tax + Excel exports
    party = await api_client.post(
        "/api/v1/parties",
        headers=headers,
        json={"name": "Caspian Buyer", "tax_id": "1500112231", "is_customer": True},
    )
    inv = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "party_id": party.json()["id"],
            "currency": "AZN",
            "lines": [
                {
                    "description": "Consulting",
                    "quantity": "1",
                    "unit_price": "2000",
                    "tax_rate": "0",
                }
            ],
        },
    )
    await api_client.post(f"/api/v1/invoicing/invoices/{inv.json()['id']}/issue", headers=headers)

    # Reviewer posts both journal entries (four-eyes)
    rev_csrf = await _login(api_client, f"rev@{slug}.az", "Reviewer123!", slug)
    rev_headers = {"X-CSRF-Token": rev_csrf}
    assert (
        await api_client.post(
            f"/api/v1/accounting/entries/{je1.json()['id']}/post", headers=rev_headers
        )
    ).status_code == 200
    assert (
        await api_client.post(
            f"/api/v1/accounting/entries/{je2.json()['id']}/post", headers=rev_headers
        )
    ).status_code == 200

    # Verify Financial Statements: Rev 1500, Exp 400, Net 1100; Assets 1100 == L+E 1100
    fs_res = await api_client.get(
        "/api/v1/accounting/financial-statements",
        params={
            "company_id": str(prov.company.id),
            "date_from": date(today.year, 1, 1).isoformat(),
            "date_to": today.isoformat(),
        },
    )
    assert fs_res.status_code == 200, fs_res.text
    fs = fs_res.json()
    assert fs["income_statement"]["total_revenue"] == "1500.000000"
    assert fs["income_statement"]["total_expense"] == "400.000000"
    assert fs["income_statement"]["net_income"] == "1100.000000"
    assert fs["balance_sheet"]["total_assets"] == "1100.000000"
    assert fs["balance_sheet"]["current_earnings"] == "1100.000000"
    assert fs["balance_sheet"]["is_balanced"] is True

    # Verify AZ Simplified Tax 2%: 2000 * 2% = 40.00 AZN
    simp_res = await api_client.get(
        "/api/v1/accounting/simplified-tax-summary",
        params={
            "company_id": str(prov.company.id),
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
        },
    )
    assert simp_res.status_code == 200
    assert simp_res.json() == [
        {
            "currency": "AZN",
            "invoice_count": 1,
            "gross_turnover": "2000.000000",
            "tax_rate_percent": "2.000000",
            "simplified_tax_payable": "40.000000",
        }
    ]

    # Verify all Excel (.xlsx) export endpoints produce valid workbooks
    for url, params, expected_sheets in (
        ("/api/v1/exports/invoices.xlsx", {}, ["Invoices"]),
        ("/api/v1/exports/aging.xlsx", {}, ["Receivables Aging"]),
        ("/api/v1/exports/stock.xlsx", {}, ["Stock Balances"]),
        (
            "/api/v1/exports/trial-balance.xlsx",
            {"company_id": str(prov.company.id)},
            ["Trial Balance"],
        ),
        (
            "/api/v1/exports/financial-statements.xlsx",
            {"company_id": str(prov.company.id)},
            ["Profit & Loss", "Balance Sheet"],
        ),
        (
            "/api/v1/exports/az-tax.xlsx",
            {
                "company_id": str(prov.company.id),
                "start_date": today.isoformat(),
                "end_date": today.isoformat(),
            },
            ["EDV (VAT 18%)", "Simplified Tax (2%)"],
        ),
    ):
        resp = await api_client.get(url, params=params)
        assert resp.status_code == 200, (url, resp.text)
        assert "spreadsheetml" in resp.headers["content-type"]
        wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        assert wb.sheetnames == expected_sheets
