"""Phase 0 real PostgreSQL proofs: RLS isolation, append-only audit, Auth/CSRF, RBAC, Money."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import provision_tenant
from corebase.core.db import clear_tenant_context, set_tenant_context
from corebase.core.models import (
    AuditLog,
    Company,
    Party,
    Role,
    RoleAssignment,
    RolePermission,
    TenantModule,
    User,
)
from corebase.core.money import Money
from corebase.core.policy import Actor, PolicyService
from corebase.core.security import hash_password


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login_client(client: AsyncClient, email: str, password: str, slug: str) -> str:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    csrf = res.json()["csrf_token"]
    assert isinstance(csrf, str) and len(csrf) >= 16
    return csrf


@pytest.mark.asyncio
async def test_health_and_ready(api_client: AsyncClient) -> None:
    h = await api_client.get("/api/v1/health")
    r = await api_client.get("/api/v1/ready")
    assert h.status_code == 200
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_rls_fails_closed_without_tenant_context_and_isolates_tenants(
    db_session: AsyncSession,
) -> None:
    slug_a, slug_b = _slug("alpha"), _slug("beta")
    t_a = await provision_tenant(
        db_session,
        slug=slug_a,
        tenant_name="Alpha LLC",
        admin_email=f"admin@{slug_a}.test",
        admin_password="StrongPassword123!",
    )
    t_b = await provision_tenant(
        db_session,
        slug=slug_b,
        tenant_name="Beta LLC",
        admin_email=f"admin@{slug_b}.test",
        admin_password="StrongPassword123!",
    )

    # Without app.tenant_id set, forced RLS must return ZERO rows (fail closed)
    await clear_tenant_context(db_session)
    assert (await db_session.scalars(select(Company))).all() == []
    assert (await db_session.scalars(select(User))).all() == []
    assert (await db_session.scalars(select(AuditLog))).all() == []

    # Under Tenant A context, only Tenant A rows are visible
    await set_tenant_context(db_session, t_a.tenant.id)
    companies_a = (await db_session.scalars(select(Company))).all()
    assert [c.id for c in companies_a] == [t_a.company.id]

    # Under Tenant B context, Tenant A rows are completely invisible
    await set_tenant_context(db_session, t_b.tenant.id)
    companies_b = (await db_session.scalars(select(Company))).all()
    assert [c.id for c in companies_b] == [t_b.company.id]
    assert await db_session.get(Company, t_a.company.id) is None


@pytest.mark.asyncio
async def test_audit_log_is_append_only_for_app_role(db_session: AsyncSession) -> None:
    slug = _slug("audit")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Audit Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    tenant_id = prov.tenant.id
    await set_tenant_context(db_session, tenant_id)
    logs = (await db_session.scalars(select(AuditLog))).all()
    assert len(logs) >= 1
    log_id = logs[0].id

    with pytest.raises(ProgrammingError):
        await db_session.execute(
            text("UPDATE audit_logs SET action = 'tampered' WHERE id = :id"),
            {"id": log_id},
        )
    await db_session.rollback()

    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(ProgrammingError):
        await db_session.execute(
            text("DELETE FROM audit_logs WHERE id = :id"),
            {"id": log_id},
        )
    await db_session.rollback()


@pytest.mark.asyncio
async def test_auth_csrf_logout_and_cross_tenant_api_isolation(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug_a, slug_b = _slug("api-a"), _slug("api-b")
    await provision_tenant(
        db_session,
        slug=slug_a,
        tenant_name="API Alpha",
        admin_email=f"admin@{slug_a}.test",
        admin_password="StrongPassword123!",
    )
    await provision_tenant(
        db_session,
        slug=slug_b,
        tenant_name="API Beta",
        admin_email=f"admin@{slug_b}.test",
        admin_password="StrongPassword123!",
    )

    csrf_a = await _login_client(api_client, f"admin@{slug_a}.test", "StrongPassword123!", slug_a)

    # Mutating request without CSRF token must be rejected with 403
    no_csrf = await api_client.post(
        "/api/v1/parties",
        json={"name": "Acme Customer", "is_customer": True},
    )
    assert no_csrf.status_code == 403

    # Create Party in Tenant A with CSRF token
    created = await api_client.post(
        "/api/v1/parties",
        headers={"X-CSRF-Token": csrf_a},
        json={"name": "Acme Customer", "code": "ACME-1", "is_customer": True},
    )
    assert created.status_code == 201, created.text
    party_id = created.json()["id"]
    assert created.json()["version"] == 1

    # Optimistic concurrency: stale version returns 409 Conflict
    updated = await api_client.patch(
        f"/api/v1/parties/{party_id}",
        headers={"X-CSRF-Token": csrf_a},
        json={"version": 1, "name": "Acme Updated"},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2

    stale = await api_client.patch(
        f"/api/v1/parties/{party_id}",
        headers={"X-CSRF-Token": csrf_a},
        json={"version": 1, "name": "Stale Overwrite"},
    )
    assert stale.status_code == 409

    # Logout revokes session
    out = await api_client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_a})
    assert out.status_code == 204
    me_after = await api_client.get("/api/v1/auth/me")
    assert me_after.status_code == 401

    # Log in as Tenant B: Tenant A's party must not exist
    await _login_client(api_client, f"admin@{slug_b}.test", "StrongPassword123!", slug_b)
    cross_get = await api_client.get(f"/api/v1/parties/{party_id}")
    assert cross_get.status_code == 404
    cross_list = await api_client.get("/api/v1/parties")
    assert cross_list.status_code == 200
    assert cross_list.json()["total"] == 0


@pytest.mark.asyncio
async def test_rbac_denies_unauthorized_user_and_inactive_module(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("rbac")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="RBAC Org",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    await set_tenant_context(db_session, prov.tenant.id)

    # Create a read-only viewer user with only core.party.read
    viewer_role = Role(tenant_id=prov.tenant.id, name="Party Viewer")
    db_session.add(viewer_role)
    await db_session.flush()
    db_session.add(
        RolePermission(
            tenant_id=prov.tenant.id,
            role_id=viewer_role.id,
            permission_key="core.party.read",
        )
    )
    viewer = User(
        tenant_id=prov.tenant.id,
        email=f"viewer@{slug}.test",
        display_name="Viewer",
        password_hash=hash_password("ViewerPass123!"),
    )
    db_session.add(viewer)
    await db_session.flush()
    db_session.add(
        RoleAssignment(
            tenant_id=prov.tenant.id,
            user_id=viewer.id,
            role_id=viewer_role.id,
            scope_type="tenant",
        )
    )
    await db_session.commit()

    csrf = await _login_client(api_client, f"viewer@{slug}.test", "ViewerPass123!", slug)
    assert (await api_client.get("/api/v1/parties")).status_code == 200
    assert (
        await api_client.post(
            "/api/v1/parties",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Blocked"},
        )
    ).status_code == 403

    # Inactive or unconsented business module is denied even if checked for admin
    await set_tenant_context(db_session, prov.tenant.id)
    admin_actor = Actor(
        tenant_id=prov.tenant.id,
        user_id=prov.admin_user.id,
        email=prov.admin_user.email,
        display_name=prov.admin_user.display_name,
    )
    assert not await PolicyService.can(db_session, admin_actor, "sales.order.read")

    db_session.add(
        TenantModule(
            tenant_id=prov.tenant.id,
            module_key="sales",
            is_enabled=False,
            consented_permissions=["sales.order.read"],
        )
    )
    await db_session.flush()
    assert not await PolicyService.can(db_session, admin_actor, "sales.order.read")


@pytest.mark.asyncio
async def test_party_search_filters_before_pagination(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("search")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Search Corp",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
    )
    await set_tenant_context(db_session, prov.tenant.id)
    for i in range(5):
        db_session.add(Party(tenant_id=prov.tenant.id, name=f"Alpha {i}", is_customer=True))
    db_session.add(Party(tenant_id=prov.tenant.id, name="Zebra Special", is_customer=True))
    await db_session.commit()

    await _login_client(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    res = await api_client.get("/api/v1/parties", params={"search": "Zebra", "limit": 2})
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 1
    assert [p["name"] for p in body["items"]] == ["Zebra Special"]


def test_money_rejects_float_and_currency_mismatch() -> None:
    with pytest.raises(TypeError):
        Money.of(12.5, "AZN")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        _ = Money.of("10.00", "AZN") + Money.of("5.00", "USD")


@given(
    a=st.decimals(min_value=Decimal("-1000000"), max_value=Decimal("1000000"), places=6),
    b=st.decimals(min_value=Decimal("-1000000"), max_value=Decimal("1000000"), places=6),
)
def test_money_addition_is_exact_and_reversible(a: Decimal, b: Decimal) -> None:
    ma = Money.of(a, "azn")
    mb = Money.of(b, "AZN")
    assert ((ma + mb) - mb) == ma
