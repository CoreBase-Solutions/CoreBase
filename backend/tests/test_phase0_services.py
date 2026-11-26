"""Real PostgreSQL 16 tests for Phase 0 Users/Roles, Numbering, Approvals, and Modules."""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.app.main import create_app
from corebase.core.bootstrap import provision_tenant
from corebase.core.db import set_tenant_context
from corebase.core.errors import ConflictError
from corebase.core.numbering import allocate_number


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
async def test_users_roles_company_scope_and_deactivation_revokes_session(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("team")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Team Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    csrf_admin = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)

    # Create a second company
    c2_res = await api_client.post(
        "/api/v1/companies",
        headers={"X-CSRF-Token": csrf_admin},
        json={"code": "SUB", "name": "Subsidiary LLC", "currency": "USD", "country_code": "US"},
    )
    assert c2_res.status_code == 201, c2_res.text
    company_b_id = c2_res.json()["id"]

    # Create custom role with company write permission only
    role_res = await api_client.post(
        "/api/v1/roles",
        headers={"X-CSRF-Token": csrf_admin},
        json={
            "name": "Branch Manager",
            "description": "Manage branches for assigned company",
            "permissions": ["core.company.read", "core.company.write"],
        },
    )
    assert role_res.status_code == 201, role_res.text
    role_id = role_res.json()["id"]

    # Create a staff user
    u_res = await api_client.post(
        "/api/v1/users",
        headers={"X-CSRF-Token": csrf_admin},
        json={
            "email": f"mgr@{slug}.test",
            "display_name": "Company A Manager",
            "password": "ManagerPass123!",
        },
    )
    assert u_res.status_code == 201, u_res.text
    mgr_id = u_res.json()["id"]

    # Assign role scoped strictly to Company A (prov.company.id)
    assign_res = await api_client.post(
        "/api/v1/role-assignments",
        headers={"X-CSRF-Token": csrf_admin},
        json={
            "user_id": mgr_id,
            "role_id": role_id,
            "scope_type": "company",
            "scope_id": str(prov.company.id),
        },
    )
    assert assign_res.status_code == 201, assign_res.text

    # Separate client logs in as Company A Manager
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as mgr:
        csrf_mgr = await _login(mgr, f"mgr@{slug}.test", "ManagerPass123!", slug)

        # Allowed on Company A
        ok_branch = await mgr.post(
            "/api/v1/branches",
            headers={"X-CSRF-Token": csrf_mgr},
            json={"company_id": str(prov.company.id), "code": "B1", "name": "Baku HQ"},
        )
        assert ok_branch.status_code == 201, ok_branch.text

        # Denied on Company B (403)
        denied_branch = await mgr.post(
            "/api/v1/branches",
            headers={"X-CSRF-Token": csrf_mgr},
            json={"company_id": company_b_id, "code": "B2", "name": "US Branch"},
        )
        assert denied_branch.status_code == 403

        # Admin deactivates manager -> manager's active session is immediately revoked
        deact = await api_client.patch(
            f"/api/v1/users/{mgr_id}/status",
            headers={"X-CSRF-Token": csrf_admin},
            json={"is_active": False},
        )
        assert deact.status_code == 200
        assert (await mgr.get("/api/v1/auth/me")).status_code == 401


@pytest.mark.asyncio
async def test_password_change_revokes_other_sessions(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("pw")
    await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="PW Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="OldPassword123!",
    )

    csrf_1 = await _login(api_client, f"admin@{slug}.test", "OldPassword123!", slug)

    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c2:
        await _login(c2, f"admin@{slug}.test", "OldPassword123!", slug)
        assert (await c2.get("/api/v1/auth/me")).status_code == 200

        ch = await api_client.post(
            "/api/v1/auth/password",
            headers={"X-CSRF-Token": csrf_1},
            json={"current_password": "OldPassword123!", "new_password": "NewPassword456!"},
        )
        assert ch.status_code == 204

        # Current session stays valid; sibling session is revoked
        assert (await api_client.get("/api/v1/auth/me")).status_code == 200
        assert (await c2.get("/api/v1/auth/me")).status_code == 401


@pytest.mark.asyncio
async def test_number_series_allocation_and_disabled_rejection(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("num")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Number Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    tenant_id = prov.tenant.id
    company_id = prov.company.id

    await set_tenant_context(db_session, tenant_id)
    n1 = await allocate_number(
        db_session, tenant_id=tenant_id, company_id=company_id, doc_type="INV"
    )
    n2 = await allocate_number(
        db_session, tenant_id=tenant_id, company_id=company_id, doc_type="INV"
    )
    await db_session.commit()
    assert n1 == "INV-00001"
    assert n2 == "INV-00002"

    # Disable via API and verify allocation fails cleanly
    csrf = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    put = await api_client.put(
        "/api/v1/number-series",
        headers={"X-CSRF-Token": csrf},
        json={
            "company_id": str(company_id),
            "doc_type": "INV",
            "prefix": "INV",
            "padding": 5,
            "is_active": False,
        },
    )
    assert put.status_code == 200

    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(ConflictError):
        await allocate_number(
            db_session, tenant_id=tenant_id, company_id=company_id, doc_type="INV"
        )
    await db_session.rollback()


@pytest.mark.asyncio
async def test_approvals_enforce_distinct_reviewer_and_reuse_pending(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("appr")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Approval Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    csrf_admin = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)

    # Create a second user with approval decide permission
    u_res = await api_client.post(
        "/api/v1/users",
        headers={"X-CSRF-Token": csrf_admin},
        json={
            "email": f"rev@{slug}.test",
            "display_name": "Reviewer",
            "password": "ReviewerPass123!",
        },
    )
    rev_id = u_res.json()["id"]
    roles_res = await api_client.get("/api/v1/roles")
    admin_role_id = roles_res.json()[0]["id"]
    await api_client.post(
        "/api/v1/role-assignments",
        headers={"X-CSRF-Token": csrf_admin},
        json={"user_id": rev_id, "role_id": admin_role_id, "scope_type": "tenant"},
    )

    # Admin requests approval twice for the same version -> reused idempotently
    req1 = await api_client.post(
        "/api/v1/approvals",
        headers={"X-CSRF-Token": csrf_admin},
        json={
            "company_id": str(prov.company.id),
            "resource_type": "sales_order",
            "resource_id": "SO-100",
            "resource_version": 1,
            "action": "confirm",
        },
    )
    assert req1.status_code == 201
    req2 = await api_client.post(
        "/api/v1/approvals",
        headers={"X-CSRF-Token": csrf_admin},
        json={
            "company_id": str(prov.company.id),
            "resource_type": "sales_order",
            "resource_id": "SO-100",
            "resource_version": 1,
            "action": "confirm",
        },
    )
    assert req2.status_code == 201
    approval_id = req1.json()["id"]
    assert req2.json()["id"] == approval_id

    # Admin cannot self-approve
    self_approve = await api_client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        headers={"X-CSRF-Token": csrf_admin},
        json={"decision": "approved"},
    )
    assert self_approve.status_code == 403

    # Reviewer approves cleanly
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as rev:
        csrf_rev = await _login(rev, f"rev@{slug}.test", "ReviewerPass123!", slug)
        ok = await rev.post(
            f"/api/v1/approvals/{approval_id}/decision",
            headers={"X-CSRF-Token": csrf_rev},
            json={"decision": "approved", "note": "Looks good"},
        )
        assert ok.status_code == 200
        assert ok.json()["status"] == "approved"
        assert ok.json()["decided_by"] == rev_id

        # Second decision on already-approved request returns 409
        again = await rev.post(
            f"/api/v1/approvals/{approval_id}/decision",
            headers={"X-CSRF-Token": csrf_rev},
            json={"decision": "rejected"},
        )
        assert again.status_code == 409


@pytest.mark.asyncio
async def test_tenant_module_activation_and_consent_api(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("mod")
    await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Module Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    csrf = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)

    put = await api_client.put(
        "/api/v1/tenant-modules/sales",
        headers={"X-CSRF-Token": csrf},
        json={"is_enabled": True, "consented_permissions": ["sales.order.read"]},
    )
    assert put.status_code == 200, put.text
    assert put.json()["is_enabled"] is True

    listing = await api_client.get("/api/v1/tenant-modules")
    assert listing.status_code == 200
    assert [m["module_key"] for m in listing.json()] == ["sales"]
