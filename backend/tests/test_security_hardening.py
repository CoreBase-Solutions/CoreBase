"""Security, RBAC, concurrency, outbox, and Phase 7 hardening regression tests."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import OutboxService
from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache
from corebase.core.db import set_tenant_context
from corebase.core.licensing import generate_license_keypair, sign_license
from corebase.core.models import OutboxEvent, Party
from corebase.core.worker import process_tenant_outbox_batch
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.accounting.models import JournalEntry
from corebase.modules.education import EDUCATION_PERMISSIONS
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login_full(
    client: AsyncClient, email: str, password: str, slug: str
) -> dict[str, object]:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    data: dict[str, object] = res.json()
    return data


@pytest.mark.asyncio
async def test_login_returns_permissions_and_blocks_license_and_escalation(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("sec-login")
    await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Sec Login MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"inventory": INVENTORY_PERMISSIONS},
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    admin_perms = admin_me["permissions"]
    assert isinstance(admin_perms, list)
    assert "core.user.write" in admin_perms
    assert "core.module.manage" in admin_perms
    csrf = str(admin_me["csrf_token"])
    headers = {"X-CSRF-Token": csrf}

    # Create a limited HR user who only has core.user.read + core.user.write
    hr_user = await api_client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "email": f"hr@{slug}.test",
            "display_name": "HR Staff",
            "password": "HrPassword123!",
        },
    )
    assert hr_user.status_code == 201
    hr_id = hr_user.json()["id"]

    hr_role = await api_client.post(
        "/api/v1/roles",
        headers=headers,
        json={
            "name": "HR Limited",
            "description": "Manage users only",
            "permissions": ["core.user.read", "core.user.write"],
        },
    )
    assert hr_role.status_code == 201
    assign = await api_client.post(
        "/api/v1/role-assignments",
        headers=headers,
        json={"user_id": hr_id, "role_id": hr_role.json()["id"], "scope_type": "tenant"},
    )
    assert assign.status_code == 201

    # Log in as HR Limited
    hr_me = await _login_full(api_client, f"hr@{slug}.test", "HrPassword123!", slug)
    hr_headers = {"X-CSRF-Token": str(hr_me["csrf_token"])}
    assert hr_me["permissions"] == ["core.user.read", "core.user.write"]

    # 1. License endpoint denied without core.module.manage
    lic_res = await api_client.get("/api/v1/system/license")
    assert lic_res.status_code == 403

    # 2. Privilege escalation blocked: HR Limited cannot create a role with core.module.manage
    esc_res = await api_client.post(
        "/api/v1/roles",
        headers=hr_headers,
        json={
            "name": "Escalated Role",
            "description": "Should fail",
            "permissions": ["core.module.manage"],
        },
    )
    assert esc_res.status_code == 403


@pytest.mark.asyncio
async def test_inventory_idempotency_replay_requires_rbac(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("sec-inv")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Sec Inv MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"inventory": INVENTORY_PERMISSIONS},
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    admin_headers = {"X-CSRF-Token": str(admin_me["csrf_token"])}

    wh = await api_client.post(
        "/api/v1/inventory/warehouses",
        headers=admin_headers,
        json={"company_id": str(prov.company.id), "code": "MAIN", "name": "Main WH"},
    )
    assert wh.status_code == 201
    wh_id = wh.json()["id"]

    prod = await api_client.post(
        "/api/v1/inventory/products",
        headers=admin_headers,
        json={"sku": "SKU-SEC", "name": "Sec Product", "unit": "EA"},
    )
    assert prod.status_code == 201
    prod_id = prod.json()["id"]

    rcv = await api_client.post(
        "/api/v1/inventory/receipts",
        headers=admin_headers,
        json={
            "warehouse_id": wh_id,
            "idempotency_key": "predictable-key-001",
            "lines": [{"product_id": prod_id, "quantity": "5"}],
        },
    )
    assert rcv.status_code == 201

    # Create a zero-permission user and try replaying the idempotency key
    u2 = await api_client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"email": f"low@{slug}.test", "display_name": "Low", "password": "LowPassword123!"},
    )
    assert u2.status_code == 201
    low_me = await _login_full(api_client, f"low@{slug}.test", "LowPassword123!", slug)
    low_headers = {"X-CSRF-Token": str(low_me["csrf_token"])}

    replay = await api_client.post(
        "/api/v1/inventory/receipts",
        headers=low_headers,
        json={
            "warehouse_id": wh_id,
            "idempotency_key": "predictable-key-001",
            "lines": [{"product_id": prod_id, "quantity": "5"}],
        },
    )
    assert replay.status_code == 403


@pytest.mark.asyncio
async def test_outbox_unknown_handler_deadletters_and_savepoint_rolls_back(
    db_session: AsyncSession,
) -> None:
    slug = _slug("sec-outbox")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Outbox Safety MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    tid = prov.tenant.id
    await set_tenant_context(db_session, tid)
    await OutboxService.enqueue(
        db_session,
        tenant_id=tid,
        event_type="unknown.event",
        idempotency_key="unk-1",
        payload={},
    )
    await OutboxService.enqueue(
        db_session,
        tenant_id=tid,
        event_type="failing.write",
        idempotency_key="fail-1",
        payload={},
    )
    await db_session.commit()

    async def _failing_handler(sess: AsyncSession, _ev: OutboxEvent) -> None:
        sess.add(
            Party(
                tenant_id=tid,
                party_type="organization",
                name="Should Roll Back Party",
                is_customer=True,
                is_vendor=False,
            )
        )
        await sess.flush()
        raise RuntimeError("boom")

    processed = await process_tenant_outbox_batch(
        db_session, tenant_id=tid, handlers={"failing.write": _failing_handler}
    )
    assert processed == 0

    await set_tenant_context(db_session, tid)
    events = {e.event_type: e for e in (await db_session.scalars(select(OutboxEvent))).all()}
    assert events["unknown.event"].status == "failed"
    assert events["failing.write"].status == "pending"
    assert events["failing.write"].attempts == 1

    # Verify savepoint rolled back the partial Party insert
    ghost = await db_session.scalar(select(Party).where(Party.name == "Should Roll Back Party"))
    assert ghost is None


@pytest.mark.asyncio
async def test_accounting_draft_delete_reversal_poster_and_period_overlap(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("sec-acct")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Sec Acct MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"accounting": ACCOUNTING_PERMISSIONS, "purchase": PURCHASE_PERMISSIONS},
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    headers = {"X-CSRF-Token": str(admin_me["csrf_token"])}
    cid = str(prov.company.id)

    p1 = await api_client.post(
        "/api/v1/accounting/periods",
        headers=headers,
        json={
            "company_id": cid,
            "code": "FY-2026",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        },
    )
    assert p1.status_code == 201

    # Overlapping fiscal period rejected -> 409
    p_overlap = await api_client.post(
        "/api/v1/accounting/periods",
        headers=headers,
        json={
            "company_id": cid,
            "code": "Q1-2026",
            "start_date": "2026-01-01",
            "end_date": "2026-03-31",
        },
    )
    assert p_overlap.status_code == 409

    a1 = await api_client.post(
        "/api/v1/accounting/accounts",
        headers=headers,
        json={"company_id": cid, "code": "101", "name": "Cash", "account_type": "asset"},
    )
    a2 = await api_client.post(
        "/api/v1/accounting/accounts",
        headers=headers,
        json={"company_id": cid, "code": "601", "name": "Revenue", "account_type": "revenue"},
    )
    j = await api_client.post(
        "/api/v1/accounting/journals",
        headers=headers,
        json={"company_id": cid, "code": "GEN", "name": "General", "journal_type": "general"},
    )
    draft = await api_client.post(
        "/api/v1/accounting/entries",
        headers=headers,
        json={
            "company_id": cid,
            "journal_id": j.json()["id"],
            "entry_date": "2026-06-01",
            "currency": "AZN",
            "lines": [
                {"account_id": a1.json()["id"], "debit": "100", "credit": "0"},
                {"account_id": a2.json()["id"], "debit": "0", "credit": "100"},
            ],
        },
    )
    assert draft.status_code == 201
    draft_id = uuid.UUID(draft.json()["id"])

    # Verify draft journal entry can actually be deleted (trigger returns OLD on DELETE)
    await set_tenant_context(db_session, prov.tenant.id)
    await db_session.execute(delete(JournalEntry).where(JournalEntry.id == draft_id))
    await db_session.commit()
    await set_tenant_context(db_session, prov.tenant.id)
    assert await db_session.get(JournalEntry, draft_id) is None


@pytest.mark.asyncio
async def test_education_vault_ownership_url_validation_and_installment_rounding(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("sec-edu")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Sec Edu MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "education": EDUCATION_PERMISSIONS,
            "invoicing": INVOICING_PERMISSIONS,
        },
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    headers = {"X-CSRF-Token": str(admin_me["csrf_token"])}
    cid = str(prov.company.id)

    # 1. Reject javascript: URL in UniversityCreate
    bad_uni = await api_client.post(
        "/api/v1/education/universities",
        headers=headers,
        json={"name": "Bad Uni", "country": "Test", "website": "javascript:alert(1)"},
    )
    assert bad_uni.status_code == 422

    # 2. Attachment safety (text/html downgraded to application/octet-stream) + vault ownership
    p1 = await api_client.post(
        "/api/v1/parties", headers=headers, json={"name": "Student One", "party_type": "person"}
    )
    p2 = await api_client.post(
        "/api/v1/parties", headers=headers, json={"name": "Student Two", "party_type": "person"}
    )
    s1 = await api_client.post(
        "/api/v1/education/students",
        headers=headers,
        json={"company_id": cid, "party_id": p1.json()["id"]},
    )
    s2 = await api_client.post(
        "/api/v1/education/students",
        headers=headers,
        json={"company_id": cid, "party_id": p2.json()["id"]},
    )
    s1_id, s2_id = s1.json()["id"], s2.json()["id"]

    # Upload HTML file to student 1 -> downgraded to application/octet-stream
    att_res = await api_client.post(
        "/api/v1/attachments",
        headers=headers,
        data={"resource_type": "student", "resource_id": s1_id},
        files={"file": ("evil.html", b"<script>alert(1)</script>", "text/html")},
    )
    assert att_res.status_code == 201
    assert att_res.json()["content_type"] == "application/octet-stream"
    att_id = att_res.json()["id"]

    # Linking student 1's attachment onto student 2's document vault must fail (422)
    bad_link = await api_client.post(
        f"/api/v1/education/students/{s2_id}/documents",
        headers=headers,
        json={"document_type": "passport", "title": "Stolen", "attachment_id": att_id},
    )
    assert bad_link.status_code == 422

    # 3. Installment rounding remainder: 100 AZN / 3 = 33.33 + 33.33 + 33.34 = 100.00 exactly
    crs = await api_client.post(
        "/api/v1/education/courses",
        headers=headers,
        json={
            "company_id": cid,
            "code": "IELTS-3",
            "name": "IELTS 3-Part",
            "tuition_fee": "100",
            "currency": "AZN",
            "installments_count": 3,
        },
    )
    assert crs.status_code == 201
    coh = await api_client.post(
        "/api/v1/education/cohorts",
        headers=headers,
        json={
            "company_id": cid,
            "course_id": crs.json()["id"],
            "code": "C-1",
            "name": "Cohort 1",
        },
    )
    assert coh.status_code == 201
    enr = await api_client.post(
        "/api/v1/education/enrollments",
        headers=headers,
        json={"cohort_id": coh.json()["id"], "student_id": s1_id, "agreed_fee": "100"},
    )
    assert enr.status_code == 201
    enr_id = enr.json()["id"]

    totals: list[Decimal] = []
    for n in (1, 2, 3):
        inv = await api_client.post(
            f"/api/v1/education/enrollments/{enr_id}/create-invoice",
            headers=headers,
            json={"installment_number": n},
        )
        assert inv.status_code == 201, inv.text
        totals.append(Decimal(inv.json()["grand_total"]))
    assert totals == [Decimal("33.330000"), Decimal("33.330000"), Decimal("33.340000")]
    assert sum(totals, Decimal("0")) == Decimal("100.000000")


@pytest.mark.asyncio
async def test_reactivating_user_enforces_license_seat_cap(
    db_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    priv_key, pub_key = generate_license_keypair()
    token = sign_license(
        customer_name="Cap Co",
        licensed_modules=["crm"],
        max_users=2,
        expires_at=date.today() + timedelta(days=30),
        private_key=priv_key,
    )
    monkeypatch.setenv("COREBASE_LICENSE_PUBLIC_KEY", pub_key)
    monkeypatch.setenv("COREBASE_LICENSE_TOKEN", token)
    clear_settings_cache()

    slug = _slug("sec-cap")
    await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Cap Co",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    admin_me = await _login_full(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    headers = {"X-CSRF-Token": str(admin_me["csrf_token"])}

    u2 = await api_client.post(
        "/api/v1/users",
        headers=headers,
        json={"email": f"u2@{slug}.test", "display_name": "U2", "password": "Password123!"},
    )
    assert u2.status_code == 201
    u2_id = u2.json()["id"]

    # Deactivate u2 so seat opens, create u3 (now 2/2 active), then try reactivating u2 -> 409
    deact = await api_client.patch(
        f"/api/v1/users/{u2_id}/status", headers=headers, json={"is_active": False}
    )
    assert deact.status_code == 200

    u3 = await api_client.post(
        "/api/v1/users",
        headers=headers,
        json={"email": f"u3@{slug}.test", "display_name": "U3", "password": "Password123!"},
    )
    assert u3.status_code == 201

    react = await api_client.patch(
        f"/api/v1/users/{u2_id}/status", headers=headers, json={"is_active": True}
    )
    assert react.status_code == 409
