"""Faza 0 regression tests: P0-SEC-1..6 and P0-FIN-1..5."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import OutboxService
from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache
from corebase.core.db import set_tenant_context
from corebase.core.licensing import generate_license_keypair, sign_license
from corebase.core.middleware import login_rate_limiter
from corebase.core.models import OutboxEvent, Role, RoleAssignment
from corebase.core.worker import process_tenant_outbox_batch
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.education import EDUCATION_PERMISSIONS
from corebase.modules.education.models import StudentDocument
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.invoicing.models import Invoice
from corebase.modules.purchase import PURCHASE_PERMISSIONS
from corebase.modules.sales import SALES_PERMISSIONS


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login_full(
    client: AsyncClient, email: str, password: str, slug: str
) -> dict[str, object]:
    login_rate_limiter.reset()
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    data: dict[str, object] = res.json()
    return data


@pytest.mark.asyncio
async def test_p0_sec1_scope_aware_rbac_and_last_admin_guard(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f0-rbac")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza0 RBAC MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"invoicing": INVOICING_PERMISSIONS},
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    admin_hdrs = {"X-CSRF-Token": str(admin_me["csrf_token"])}
    admin_id = str(prov.admin_user.id)

    # 1. Last active Tenant Admin cannot be deactivated or have role revoked (409)
    deact_admin = await api_client.patch(
        f"/api/v1/users/{admin_id}/status",
        headers=admin_hdrs,
        json={"is_active": False},
    )
    assert deact_admin.status_code == 409

    await set_tenant_context(db_session, prov.tenant.id)
    admin_role = await db_session.scalar(select(Role).where(Role.name == "Tenant Admin"))
    assert admin_role is not None
    admin_assignment = await db_session.scalar(
        select(RoleAssignment).where(
            RoleAssignment.user_id == prov.admin_user.id,
            RoleAssignment.role_id == admin_role.id,
        )
    )
    assert admin_assignment is not None
    revoke_last = await api_client.delete(
        f"/api/v1/role-assignments/{admin_assignment.id}", headers=admin_hdrs
    )
    assert revoke_last.status_code == 409

    # 2. Create Company-Scoped HR user (only has core.user.write at Company A scope)
    co_b = await api_client.post(
        "/api/v1/companies",
        headers=admin_hdrs,
        json={"code": "CO-B", "name": "Branch B MMC", "currency": "AZN"},
    )
    assert co_b.status_code == 201
    co_b_id = co_b.json()["id"]

    hr_role = await api_client.post(
        "/api/v1/roles",
        headers=admin_hdrs,
        json={
            "name": "Company HR",
            "description": "HR scoped to one company",
            "permissions": ["core.user.read", "core.user.write", "invoicing.invoice.read"],
        },
    )
    assert hr_role.status_code == 201
    hr_role_id = hr_role.json()["id"]

    hr_u = await api_client.post(
        "/api/v1/users",
        headers=admin_hdrs,
        json={
            "email": f"cohr@{slug}.test",
            "display_name": "Company HR",
            "password": "HrPassword123!",
        },
    )
    assert hr_u.status_code == 201
    hr_id = hr_u.json()["id"]

    # Assign HR role ONLY at Company A scope
    assign_hr = await api_client.post(
        "/api/v1/role-assignments",
        headers=admin_hdrs,
        json={
            "user_id": hr_id,
            "role_id": hr_role_id,
            "scope_type": "company",
            "scope_id": str(prov.company.id),
        },
    )
    assert assign_hr.status_code == 201

    # Also create a target user
    target_u = await api_client.post(
        "/api/v1/users",
        headers=admin_hdrs,
        json={
            "email": f"staff@{slug}.test",
            "display_name": "Staff",
            "password": "StaffPassword123!",
        },
    )
    assert target_u.status_code == 201
    target_id = target_u.json()["id"]

    # Log in as Company HR
    hr_me = await _login_full(api_client, f"cohr@{slug}.test", "HrPassword123!", slug)
    hr_hdrs = {"X-CSRF-Token": str(hr_me["csrf_token"])}

    # 2a. Company-scoped user CANNOT create a reusable tenant-wide role -> 403
    create_role_res = await api_client.post(
        "/api/v1/roles",
        headers=hr_hdrs,
        json={"name": "EscRole", "permissions": ["invoicing.invoice.read"]},
    )
    assert create_role_res.status_code == 403

    # 2b. Company-scoped user CANNOT assign Tenant Admin role -> 403
    assign_admin = await api_client.post(
        "/api/v1/role-assignments",
        headers=hr_hdrs,
        json={
            "user_id": target_id,
            "role_id": str(admin_role.id),
            "scope_type": "tenant",
        },
    )
    assert assign_admin.status_code == 403

    # 2c. Company-scoped user CANNOT assign their own HR role at tenant scope or Company B -> 403
    assign_tenant_esc = await api_client.post(
        "/api/v1/role-assignments",
        headers=hr_hdrs,
        json={"user_id": target_id, "role_id": hr_role_id, "scope_type": "tenant"},
    )
    assert assign_tenant_esc.status_code == 403

    assign_other_co = await api_client.post(
        "/api/v1/role-assignments",
        headers=hr_hdrs,
        json={
            "user_id": target_id,
            "role_id": hr_role_id,
            "scope_type": "company",
            "scope_id": co_b_id,
        },
    )
    assert assign_other_co.status_code == 403

    # 2d. Company HR CANNOT reset Tenant Admin's password (privilege dominance) -> 403
    reset_admin = await api_client.post(
        f"/api/v1/users/{admin_id}/reset-password",
        headers=hr_hdrs,
        json={"new_password": "HijackedPassword123!"},
    )
    assert reset_admin.status_code == 403


@pytest.mark.asyncio
async def test_p0_sec3_db_grants_case_insensitive_email_and_attachment_fk(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f0-db")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza0 DB MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"education": EDUCATION_PERMISSIONS},
    )
    tenant_id = prov.tenant.id
    company_id = str(prov.company.id)

    # 1. corebase_app cannot INSERT into tenants or alembic_version
    with pytest.raises(DBAPIError):
        await db_session.execute(
            text("INSERT INTO tenants (id, slug, name) VALUES (:id, :slug, 'Rogue')"),
            {"id": str(uuid.uuid4()), "slug": f"rogue-{uuid.uuid4().hex[:6]}"},
        )
    await db_session.rollback()

    with pytest.raises(DBAPIError):
        await db_session.execute(
            text("INSERT INTO alembic_version (version_num) VALUES ('99999999_fake')")
        )
    await db_session.rollback()

    # 2. Case-insensitive email uniqueness -> 409
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    hdrs = {"X-CSRF-Token": str(admin_me["csrf_token"])}
    dup_user = await api_client.post(
        "/api/v1/users",
        headers=hdrs,
        json={
            "email": f"ADMIN@{slug}.TEST",
            "display_name": "Duplicate Upper",
            "password": "Password123!",
        },
    )
    assert dup_user.status_code == 409

    # 3. Composite FK ON DELETE SET NULL on edu_student_documents.attachment_id
    party = await api_client.post(
        "/api/v1/parties",
        headers=hdrs,
        json={"name": "FK Student", "party_type": "person"},
    )
    stu = await api_client.post(
        "/api/v1/education/students",
        headers=hdrs,
        json={"company_id": company_id, "party_id": party.json()["id"]},
    )
    stu_id = stu.json()["id"]
    att = await api_client.post(
        "/api/v1/attachments",
        headers=hdrs,
        data={"resource_type": "student", "resource_id": stu_id},
        files={"file": ("passport.pdf", b"%PDF-1.4 sample", "application/pdf")},
    )
    assert att.status_code == 201
    att_id = att.json()["id"]

    doc = await api_client.post(
        f"/api/v1/education/students/{stu_id}/documents",
        headers=hdrs,
        json={"document_type": "passport", "title": "Passport", "attachment_id": att_id},
    )
    assert doc.status_code == 201
    doc_id = uuid.UUID(doc.json()["id"])

    # Deleting the attachment must NULL out student_document.attachment_id cleanly
    del_att = await api_client.delete(f"/api/v1/attachments/{att_id}", headers=hdrs)
    assert del_att.status_code == 204

    await set_tenant_context(db_session, tenant_id)
    refreshed_doc = await db_session.get(StudentDocument, doc_id)
    assert refreshed_doc is not None
    assert refreshed_doc.attachment_id is None


@pytest.mark.asyncio
async def test_p0_sec5_6_attachment_locked_guard_runtime_license_and_outbox_error(
    db_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slug = _slug("f0-sec56")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza0 Sec56 MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"accounting": ACCOUNTING_PERMISSIONS},
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    hdrs = {"X-CSRF-Token": str(admin_me["csrf_token"])}
    cid = str(prov.company.id)

    # Allow 1-accountant posting on this company so we can post a JE quickly
    upd_co = await api_client.patch(
        f"/api/v1/companies/{cid}",
        headers=hdrs,
        json={"require_four_eyes": False, "version": prov.company.version},
    )
    assert upd_co.status_code == 200

    today = datetime.now(UTC).date()
    await api_client.post(
        "/api/v1/accounting/periods",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": f"FY-{today.year}",
            "start_date": date(today.year, 1, 1).isoformat(),
            "end_date": date(today.year, 12, 31).isoformat(),
        },
    )
    a1 = await api_client.post(
        "/api/v1/accounting/accounts",
        headers=hdrs,
        json={"company_id": cid, "code": "101", "name": "Cash", "account_type": "asset"},
    )
    a2 = await api_client.post(
        "/api/v1/accounting/accounts",
        headers=hdrs,
        json={"company_id": cid, "code": "601", "name": "Rev", "account_type": "revenue"},
    )
    j = await api_client.post(
        "/api/v1/accounting/journals",
        headers=hdrs,
        json={"company_id": cid, "code": "GEN", "name": "General", "journal_type": "general"},
    )
    je = await api_client.post(
        "/api/v1/accounting/entries",
        headers=hdrs,
        json={
            "company_id": cid,
            "journal_id": j.json()["id"],
            "entry_date": today.isoformat(),
            "currency": "AZN",
            "lines": [
                {"account_id": a1.json()["id"], "debit": "50", "credit": "0"},
                {"account_id": a2.json()["id"], "debit": "0", "credit": "50"},
            ],
        },
    )
    je_id = je.json()["id"]

    # Upload attachment while draft -> 201, download works with SHA-256 streaming
    att = await api_client.post(
        "/api/v1/attachments",
        headers=hdrs,
        data={"resource_type": "journal_entry", "resource_id": je_id},
        files={"file": ("voucher.txt", b"supporting doc", "text/plain")},
    )
    assert att.status_code == 201
    att_id = att.json()["id"]
    dl = await api_client.get(f"/api/v1/attachments/{att_id}/download")
    assert dl.status_code == 200
    assert dl.content == b"supporting doc"

    # Post the journal entry -> deleting or adding attachments is now blocked (409)
    post_res = await api_client.post(f"/api/v1/accounting/entries/{je_id}/post", headers=hdrs)
    assert post_res.status_code == 200

    del_locked = await api_client.delete(f"/api/v1/attachments/{att_id}", headers=hdrs)
    assert del_locked.status_code == 409

    add_locked = await api_client.post(
        "/api/v1/attachments",
        headers=hdrs,
        data={"resource_type": "journal_entry", "resource_id": je_id},
        files={"file": ("late.txt", b"too late", "text/plain")},
    )
    assert add_locked.status_code == 409

    # Outbox last_error recorded on failure
    await set_tenant_context(db_session, prov.tenant.id)
    await OutboxService.enqueue(
        db_session,
        tenant_id=prov.tenant.id,
        event_type="boom.test",
        idempotency_key="boom-err-1",
        payload={},
    )
    await db_session.commit()

    async def _boom(_s: AsyncSession, _e: OutboxEvent) -> None:
        raise ValueError("smtp connection refused")

    await process_tenant_outbox_batch(
        db_session, tenant_id=prov.tenant.id, handlers={"boom.test": _boom}
    )
    await set_tenant_context(db_session, prov.tenant.id)
    ev = await db_session.scalar(
        select(OutboxEvent).where(OutboxEvent.idempotency_key == "boom-err-1")
    )
    assert ev is not None
    assert ev.last_error is not None
    assert "smtp connection refused" in ev.last_error

    # License module enforcement + runtime expiration enforcement
    priv_key, pub_key = generate_license_keypair()
    limited_tok = sign_license(
        customer_name="Limited Co",
        licensed_modules=["accounting"],
        max_users=10,
        expires_at=today + timedelta(days=30),
        private_key=priv_key,
    )
    monkeypatch.setenv("COREBASE_LICENSE_PUBLIC_KEY", pub_key)
    monkeypatch.setenv("COREBASE_LICENSE_TOKEN", limited_tok)
    clear_settings_cache()

    # Enabling unlicensed module 'crm' -> 403
    unlic_mod = await api_client.put(
        "/api/v1/tenant-modules/crm",
        headers=hdrs,
        json={"is_enabled": True, "consented_permissions": []},
    )
    assert unlic_mod.status_code == 403

    # Expired license blocks business endpoints at runtime (403) while /health stays 200
    expired_tok = sign_license(
        customer_name="Expired Co",
        licensed_modules=["accounting"],
        max_users=10,
        expires_at=today - timedelta(days=2),
        private_key=priv_key,
    )
    monkeypatch.setenv("COREBASE_LICENSE_TOKEN", expired_tok)
    clear_settings_cache()

    blocked_biz = await api_client.get("/api/v1/companies")
    assert blocked_biz.status_code == 403
    health_ok = await api_client.get("/api/v1/health")
    assert health_ok.status_code == 200
    me_ok = await api_client.get("/api/v1/auth/me")
    assert me_ok.status_code == 200


@pytest.mark.asyncio
async def test_p0_fin1_2_3_credit_note_historical_aging_and_minor_unit_rounding(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f0-fin123")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza0 Finance MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "invoicing": INVOICING_PERMISSIONS,
            "accounting": ACCOUNTING_PERMISSIONS,
        },
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    hdrs = {"X-CSRF-Token": str(admin_me["csrf_token"])}
    cid = str(prov.company.id)

    party = await api_client.post(
        "/api/v1/parties", headers=hdrs, json={"name": "Fin Buyer", "is_customer": True}
    )
    party_id = party.json()["id"]

    # 1. Minor-unit rounding (P0-FIN-3): 33.333 * 1 = 33.33 AZN; 18% VAT = 6.00 AZN -> 39.33 AZN
    rnd_inv = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=hdrs,
        json={
            "company_id": cid,
            "party_id": party_id,
            "currency": "AZN",
            "lines": [
                {
                    "description": "Fractional unit",
                    "quantity": "1",
                    "unit_price": "33.333",
                    "tax_rate": "18",
                }
            ],
        },
    )
    assert rnd_inv.status_code == 201
    assert rnd_inv.json()["subtotal"] == "33.330000"
    assert rnd_inv.json()["tax_total"] == "6.000000"
    assert rnd_inv.json()["grand_total"] == "39.330000"

    # 2. Historical Aging (P0-FIN-2) + Partial/Full Credit Notes (P0-FIN-1)
    today = datetime.now(UTC).date()
    inv = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=hdrs,
        json={
            "company_id": cid,
            "party_id": party_id,
            "currency": "AZN",
            "due_date": (today - timedelta(days=15)).isoformat(),
            "lines": [
                {
                    "description": "Annual Retainer",
                    "quantity": "1",
                    "unit_price": "1000",
                    "tax_rate": "0",
                }
            ],
        },
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]
    iss = await api_client.post(f"/api/v1/invoicing/invoices/{inv_id}/issue", headers=hdrs)
    assert iss.status_code == 200

    # Backdate issue_date to 20 days ago so we can verify historical as_of
    await set_tenant_context(db_session, prov.tenant.id)
    inv_row = await db_session.get(Invoice, uuid.UUID(inv_id))
    assert inv_row is not None
    inv_row.issue_date = today - timedelta(days=20)
    await db_session.commit()

    # Record 200 AZN payment dated 5 days ago
    pay = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_id}/payments",
        headers=hdrs,
        json={
            "payment_date": (today - timedelta(days=5)).isoformat(),
            "amount": "200.00",
            "method": "bank_transfer",
        },
    )
    assert pay.status_code == 201

    # Aging as of 10 days ago (BEFORE payment) -> full 1000.00 open (current, not yet due)
    aging_past = await api_client.get(
        "/api/v1/invoicing/aging",
        params={"as_of": (today - timedelta(days=10)).isoformat()},
    )
    assert aging_past.status_code == 200
    assert aging_past.json()[0]["total_due"] == "1000.000000"

    # Aging as of today (AFTER 200 payment) -> 800.00 open in 1-30 days overdue bucket
    aging_now = await api_client.get(
        "/api/v1/invoicing/aging",
        params={"as_of": today.isoformat()},
    )
    assert aging_now.status_code == 200
    assert aging_now.json()[0]["days_1_30"] == "800.000000"

    # Partial Credit Note of 300 AZN -> original amount_due drops from 800 to 500
    cn1 = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_id}/credit-note",
        headers=hdrs,
        json={"amount": "300", "reason": "Partial rebate"},
    )
    assert cn1.status_code == 201, cn1.text
    assert cn1.json()["doc_type"] == "credit_note"
    assert cn1.json()["grand_total"] == "300.000000"

    orig_after_cn1 = await api_client.get(f"/api/v1/invoicing/invoices/{inv_id}")
    assert orig_after_cn1.json()["amount_due"] == "500.000000"
    assert orig_after_cn1.json()["status"] == "partially_paid"

    # Over-crediting (800 > remaining creditable 700 of 1000 total) rejected -> 409
    cn_over = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_id}/credit-note",
        headers=hdrs,
        json={"amount": "800", "reason": "Too big"},
    )
    assert cn_over.status_code == 409

    # Credit Note -> Journal Draft reverses Debit/Credit (Dr Revenue, Cr AR)
    await api_client.post(f"/api/v1/accounting/companies/{cid}/seed-coa", headers=hdrs)
    j = await api_client.post(
        "/api/v1/accounting/journals",
        headers=hdrs,
        json={"company_id": cid, "code": "SAL", "name": "Sales", "journal_type": "sales"},
    )
    accts = {
        a["code"]: a["id"]
        for a in (
            await api_client.get("/api/v1/accounting/accounts", params={"company_id": cid})
        ).json()
    }
    cn_draft = await api_client.post(
        f"/api/v1/invoicing/invoices/{cn1.json()['id']}/create-journal-draft",
        headers=hdrs,
        json={
            "journal_id": j.json()["id"],
            "ar_account_id": accts["211"],
            "revenue_account_id": accts["601"],
            "tax_account_id": accts["521"],
        },
    )
    assert cn_draft.status_code == 201, cn_draft.text
    lines = cn_draft.json()["lines"]
    by_acct = {ln["account_id"]: ln for ln in lines}
    assert Decimal(by_acct[accts["601"]]["debit"]) == Decimal("300")
    assert Decimal(by_acct[accts["601"]]["credit"]) == Decimal("0")
    assert Decimal(by_acct[accts["211"]]["credit"]) == Decimal("300")
    assert Decimal(by_acct[accts["211"]]["debit"]) == Decimal("0")

    # Remaining 500 AZN credit note closes original invoice as 'paid'
    cn2 = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_id}/credit-note",
        headers=hdrs,
        json={"amount": "500", "reason": "Final credit"},
    )
    assert cn2.status_code == 201
    orig_final = await api_client.get(f"/api/v1/invoicing/invoices/{inv_id}")
    assert orig_final.json()["amount_due"] == "0.000000"
    assert orig_final.json()["status"] == "paid"


@pytest.mark.asyncio
async def test_p0_fin4_company_scoped_list_isolation(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f0-co-iso")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza0 MultiCo MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "invoicing": INVOICING_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
            "sales": SALES_PERMISSIONS,
            "inventory": INVENTORY_PERMISSIONS,
            "accounting": ACCOUNTING_PERMISSIONS,
            "education": EDUCATION_PERMISSIONS,
        },
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    hdrs = {"X-CSRF-Token": str(admin_me["csrf_token"])}
    co_a = str(prov.company.id)
    co_b = (
        await api_client.post(
            "/api/v1/companies",
            headers=hdrs,
            json={"code": "SUB-B", "name": "Subsidiary B MMC", "currency": "AZN"},
        )
    ).json()["id"]

    party = (
        await api_client.post(
            "/api/v1/parties",
            headers=hdrs,
            json={"name": "Shared Partner", "is_customer": True, "is_vendor": True},
        )
    ).json()["id"]

    # Create invoices, bills, sales orders in BOTH companies
    for cid, label in ((co_a, "Company A"), (co_b, "Company B")):
        inv = await api_client.post(
            "/api/v1/invoicing/invoices",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party,
                "currency": "AZN",
                "lines": [
                    {"description": label, "quantity": "1", "unit_price": "100", "tax_rate": "0"}
                ],
            },
        )
        assert inv.status_code == 201
        await api_client.post(f"/api/v1/invoicing/invoices/{inv.json()['id']}/issue", headers=hdrs)
        bill = await api_client.post(
            "/api/v1/purchase/bills",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party,
                "currency": "AZN",
                "lines": [
                    {"description": label, "quantity": "1", "unit_price": "50", "tax_rate": "0"}
                ],
            },
        )
        assert bill.status_code == 201

    # Create a reader user scoped strictly to Company A
    co_a_role = (
        await api_client.post(
            "/api/v1/roles",
            headers=hdrs,
            json={
                "name": "CoA Reader",
                "permissions": [
                    "invoicing.invoice.read",
                    "purchase.bill.read",
                    "purchase.order.read",
                    "sales.order.read",
                    "inventory.stock.read",
                    "accounting.entry.read",
                    "education.student.read",
                ],
            },
        )
    ).json()["id"]
    u_a = (
        await api_client.post(
            "/api/v1/users",
            headers=hdrs,
            json={
                "email": f"coa@{slug}.test",
                "display_name": "CoA User",
                "password": "CoaPassword123!",
            },
        )
    ).json()["id"]
    await api_client.post(
        "/api/v1/role-assignments",
        headers=hdrs,
        json={"user_id": u_a, "role_id": co_a_role, "scope_type": "company", "scope_id": co_a},
    )

    await _login_full(api_client, f"coa@{slug}.test", "CoaPassword123!", slug)

    # Without company_id, user ONLY sees Company A's invoices & bills
    inv_list = await api_client.get("/api/v1/invoicing/invoices")
    assert inv_list.status_code == 200
    assert inv_list.json()["total"] == 1
    assert inv_list.json()["items"][0]["company_id"] == co_a

    bill_list = await api_client.get("/api/v1/purchase/bills")
    assert bill_list.status_code == 200
    assert bill_list.json()["total"] == 1
    assert bill_list.json()["items"][0]["company_id"] == co_a

    # Summary & aging also strictly scoped to Company A (100 AZN, not 200)
    summary = await api_client.get("/api/v1/invoicing/summary")
    assert summary.status_code == 200
    assert summary.json()[0]["total_due"] == "100.000000"

    # Explicit request for Company B is rejected (403)
    inv_b = await api_client.get("/api/v1/invoicing/invoices", params={"company_id": co_b})
    assert inv_b.status_code == 403


@pytest.mark.asyncio
async def test_p0_fin5_draft_only_void_bill_crud_and_four_eyes_toggle(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f0-fin5")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza0 Fin5 MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "invoicing": INVOICING_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
            "accounting": ACCOUNTING_PERMISSIONS,
        },
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    hdrs = {"X-CSRF-Token": str(admin_me["csrf_token"])}
    cid = str(prov.company.id)

    party_id = (
        await api_client.post(
            "/api/v1/parties",
            headers=hdrs,
            json={"name": "Counterparty", "is_customer": True, "is_vendor": True},
        )
    ).json()["id"]

    # 1. Invoice void is draft-only; issued invoice cannot be voided (409)
    inv_draft = (
        await api_client.post(
            "/api/v1/invoicing/invoices",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party_id,
                "currency": "AZN",
                "lines": [
                    {"description": "Draft", "quantity": "1", "unit_price": "10", "tax_rate": "0"}
                ],
            },
        )
    ).json()
    void_draft = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_draft['id']}/void", headers=hdrs
    )
    assert void_draft.status_code == 200
    assert void_draft.json()["status"] == "void"

    inv_issued = (
        await api_client.post(
            "/api/v1/invoicing/invoices",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party_id,
                "currency": "AZN",
                "lines": [
                    {"description": "Issued", "quantity": "1", "unit_price": "20", "tax_rate": "0"}
                ],
            },
        )
    ).json()
    await api_client.post(f"/api/v1/invoicing/invoices/{inv_issued['id']}/issue", headers=hdrs)
    void_issued = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_issued['id']}/void", headers=hdrs
    )
    assert void_issued.status_code == 409

    # 2. PurchaseBill GET / PATCH / eqaime_number / void + PurchaseOrder GET
    po = (
        await api_client.post(
            "/api/v1/purchase/orders",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party_id,
                "currency": "AZN",
                "lines": [
                    {"description": "Paper", "quantity": "2", "unit_price": "15", "tax_rate": "0"}
                ],
            },
        )
    ).json()
    po_get = await api_client.get(f"/api/v1/purchase/orders/{po['id']}")
    assert po_get.status_code == 200
    assert po_get.json()["grand_total"] == "30.000000"

    bill = (
        await api_client.post(
            "/api/v1/purchase/bills",
            headers=hdrs,
            json={
                "company_id": cid,
                "party_id": party_id,
                "eqaime_number": "EQ-2026-0001",
                "currency": "AZN",
                "lines": [
                    {
                        "description": "Hosting",
                        "quantity": "1",
                        "unit_price": "100",
                        "tax_rate": "18",
                    }
                ],
            },
        )
    ).json()
    assert bill["eqaime_number"] == "EQ-2026-0001"

    bill_get = await api_client.get(f"/api/v1/purchase/bills/{bill['id']}")
    assert bill_get.status_code == 200

    bill_patch = await api_client.patch(
        f"/api/v1/purchase/bills/{bill['id']}",
        headers=hdrs,
        json={"eqaime_number": "EQ-2026-0002", "version": bill["version"]},
    )
    assert bill_patch.status_code == 200
    assert bill_patch.json()["eqaime_number"] == "EQ-2026-0002"

    bill_void = await api_client.post(f"/api/v1/purchase/bills/{bill['id']}/void", headers=hdrs)
    assert bill_void.status_code == 200
    assert bill_void.json()["status"] == "void"

    # 3. Four-eyes toggle (require_four_eyes=True blocks self-post; False allows it)
    today = datetime.now(UTC).date()
    await api_client.post(
        "/api/v1/accounting/periods",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": f"FY-{today.year}",
            "start_date": date(today.year, 1, 1).isoformat(),
            "end_date": date(today.year, 12, 31).isoformat(),
        },
    )
    a1 = (
        await api_client.post(
            "/api/v1/accounting/accounts",
            headers=hdrs,
            json={"company_id": cid, "code": "101", "name": "Cash", "account_type": "asset"},
        )
    ).json()["id"]
    a2 = (
        await api_client.post(
            "/api/v1/accounting/accounts",
            headers=hdrs,
            json={"company_id": cid, "code": "601", "name": "Sales", "account_type": "revenue"},
        )
    ).json()["id"]
    j = (
        await api_client.post(
            "/api/v1/accounting/journals",
            headers=hdrs,
            json={"company_id": cid, "code": "GEN", "name": "General"},
        )
    ).json()["id"]
    je = (
        await api_client.post(
            "/api/v1/accounting/entries",
            headers=hdrs,
            json={
                "company_id": cid,
                "journal_id": j,
                "entry_date": today.isoformat(),
                "currency": "AZN",
                "lines": [
                    {"account_id": a1, "debit": "75", "credit": "0"},
                    {"account_id": a2, "debit": "0", "credit": "75"},
                ],
            },
        )
    ).json()

    # Default require_four_eyes=True -> creator cannot post own entry (403)
    self_post_blocked = await api_client.post(
        f"/api/v1/accounting/entries/{je['id']}/post", headers=hdrs
    )
    assert self_post_blocked.status_code == 403

    # Toggle require_four_eyes=False -> creator CAN post (app + DB trigger allow)
    co_upd = await api_client.patch(
        f"/api/v1/companies/{cid}",
        headers=hdrs,
        json={"require_four_eyes": False, "version": prov.company.version},
    )
    assert co_upd.status_code == 200
    assert co_upd.json()["require_four_eyes"] is False

    self_post_ok = await api_client.post(
        f"/api/v1/accounting/entries/{je['id']}/post", headers=hdrs
    )
    assert self_post_ok.status_code == 200
    assert self_post_ok.json()["status"] == "posted"
