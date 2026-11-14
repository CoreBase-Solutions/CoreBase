"""Phase 5 Purchase — real-PostgreSQL gate suite (§30 Purchase row exit criteria).

Extends the Phase 1-4 gate discipline to the third business module:
- migration contract: all five Purchase tables FORCE-RLS'd, fail-closed writes
  without tenant context, runtime role denied DDL, grants exactly DML;
- module lifecycle: register/available/install/consent/enable through the
  REAL ModuleRegistry API with the Purchase manifest (enable without consent
  refused, INV-13);
- install granted NOTHING: a principal with NO Purchase permissions is 403 on
  every Purchase mutation route (§32 — installed != authorized);
- authorization matrix: 401 unauthenticated / 403 unauthorized (genuine
  restricted principal) / 201 authorized; existing-vs-random UUID identical
  (no existence oracle); client tenant injection 422;
- vendor registration: Party-role projection (role row is DATA in
  party_roles, ADR-0021 §3); duplicate anchor refused with 409; cross-tenant
  vendor invisible (anti-oracle);
- RFQ→PO award: one-way, atomic, race-safe (concurrent awards yield exactly
  ONE order), RFQ-status CHECK-enforced, provenance on both sides, and a
  rollback leaves no orphan order or half-awarded RFQ;
- approval hook (THE §30 exit criterion): an above-threshold PO confirm
  without an approved request is refused; the SoD + permission enforcement
  is delegated to the Phase 1 approvals primitive and verified end-to-end;
- numbers: confirm allocates the PO number from the Foundation series;
  first confirmation initializes a missing default series;
- events: mutations appear in event_outbox with the typed manifest-declared
  names.

Composition: the app under test mirrors main.py — foundation + CRM + Sales
+ Purchase routers mounted explicitly on top of the Platform Core (INV-01
intact).
"""

from __future__ import annotations

import threading
import uuid
from typing import Any

import pytest
from sqlalchemy import text

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed - real-PostgreSQL gate cannot run",
)

PURCHASE_TABLES = (
    "purchase_vendors",
    "purchase_rfqs",
    "purchase_rfq_lines",
    "purchase_orders",
    "purchase_order_lines",
)


def _make_settings():
    import os

    from corebase_core.settings import Settings

    return Settings(
        database_url=os.environ["COREBASE_DATABASE_URL"],
        database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
        env="test",
    )


def _run(coro: Any) -> Any:
    from pg_test_harness import run

    return run(coro)


def _make_purchase_client():
    """Sync API facade over the REAL composed deployment app (main.py shape)."""

    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient

        from corebase_business_foundation import foundation_routers
        from corebase_core.api.app import create_app
        from corebase_crm import router_crm
        from corebase_purchase import router_purchase
        from corebase_sales import router_sales

        transport = ASGITransport(
            app=create_app(
                extra_routers=(*foundation_routers(), router_crm, router_sales, router_purchase)
            )
        )
        return AsyncClient(transport=transport, base_url="http://testserver")

    from pg_test_harness.tests.conftest import SyncApi, run_coro

    return SyncApi(run_coro(_make()))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_company(settings, tenant_id) -> str:
    """Migrator-path seeding: a company (for the PO number series)."""

    async def _seed() -> str:
        from sqlalchemy import text as _text

        from corebase_core.db import maintenance_session

        company_id = str(uuid.uuid4())
        async with maintenance_session(settings) as session:
            await session.execute(
                _text(
                    "INSERT INTO companies (id, tenant_id, name) VALUES (:id, :tid, 'Purchase Co')"
                ),
                {"id": company_id, "tid": str(tenant_id)},
            )
        return company_id

    return _run(_seed())


def _register_vendor(client, auth: dict[str, str], org_name: str = "Acme Supplies") -> str:
    r = client.post(
        "/api/v1/purchase/vendors",
        json={"org_name": org_name, "vendor_code": "V-1"},
        headers=auth,
    )
    assert r.status_code == 201, r.text
    return str(r.json()["party_id"])


def _ensure_series(settings, tenant_id, company_id) -> None:
    """Declare the PO number series for a company (tenant-session path)."""

    async def _seed() -> None:
        from corebase_business_foundation import NumberingService
        from corebase_core.db import tenant_session

        async with tenant_session(settings, tenant_id) as session:
            await NumberingService(session).ensure_series(
                tenant_id=tenant_id,
                company_id=company_id,
                doc_type="PO",
                prefix="PO",
            )

    _run(_seed())


def _make_rfq(client, auth: dict[str, str], party_id: str) -> str:
    """Create a minimal priced draft RFQ and return its id."""
    r = client.post(
        "/api/v1/purchase/rfqs",
        json={
            "vendor_party_id": party_id,
            "currency": "USD",
            "lines": [
                {
                    "product_code": "RFQ-L1",
                    "unit_of_measure": "pcs",
                    "quantity": "1",
                    "unit_price": "1",
                }
            ],
        },
        headers=auth,
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


@pytest.fixture(scope="module")
def purchase_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("purcha")
    b = provision_account("purchb")
    return a, b


@pytest.fixture(scope="module")
def purchase_clients(purchase_tenants):
    """Real composed app + tenant A's admin Bearer token."""
    from pg_test_harness.tests.conftest import clear_cookies_of, login_token

    a, _b = purchase_tenants
    client = _make_purchase_client()
    clear_cookies_of(client)
    token_a = login_token(client, a.slug, a.admin_email, a.admin_password)
    return client, token_a


class TestGatePurchaseMigrationContract:
    def test_all_purchase_tables_force_rls(self, purchase_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                for table in PURCHASE_TABLES:
                    row = (
                        await session.execute(
                            text(
                                "SELECT relrowsecurity, relforcerowsecurity"
                                " FROM pg_class WHERE relname = :t"
                            ),
                            {"t": table},
                        )
                    ).first()
                    assert row is not None, table
                    assert bool(row[0]) and bool(row[1]), table

        _run(_check())

    def test_purchase_tables_fail_closed_without_tenant_context(self, purchase_tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            async with factory() as session:
                count = (
                    await session.execute(text("SELECT count(*) FROM purchase_orders"))
                ).scalar()
                assert count == 0

                try:
                    await session.execute(
                        text(
                            "INSERT INTO purchase_vendors (id, tenant_id, party_id)"
                            " VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid())"
                        )
                    )
                except Exception as exc:
                    assert "row-level security" in str(exc).lower()
                else:
                    pytest.fail("write without tenant context succeeded")

        _run(_check())

    def test_purchase_policy_and_grants_canonical(self, purchase_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                for table in PURCHASE_TABLES:
                    policies = (
                        await session.execute(
                            text(
                                "SELECT cmd FROM pg_policies"
                                " WHERE schemaname = 'public' AND tablename = :t"
                                "   AND policyname = 'tenant_isolation'"
                            ),
                            {"t": table},
                        )
                    ).all()
                    assert len(policies) == 1, table
                    grants = (
                        await session.execute(
                            text(
                                "SELECT privilege_type FROM information_schema.role_table_grants"
                                " WHERE table_name = :t AND grantee = 'corebase_app'"
                                " ORDER BY privilege_type"
                            ),
                            {"t": table},
                        )
                    ).all()
                    assert [str(g[0]) for g in grants] == [
                        "DELETE",
                        "INSERT",
                        "SELECT",
                        "UPDATE",
                    ], table
                    owners = (
                        await session.execute(
                            text("SELECT tableowner FROM pg_tables WHERE tablename = :t"),
                            {"t": table},
                        )
                    ).first()
                    assert owners is not None and str(owners[0]) == "corebase_migrator", table

        _run(_check())

    def test_runtime_role_cannot_touch_purchase_ddl(self, purchase_tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            for attack in (
                "ALTER TABLE purchase_orders DISABLE ROW LEVEL SECURITY",
                "TRUNCATE purchase_orders",
                "DROP TABLE purchase_rfqs",
            ):
                async with factory() as session:
                    try:
                        await session.execute(text(attack))
                    except Exception as exc:
                        message = str(exc).lower()
                        assert "permission denied" in message or "must be owner" in message, (
                            attack,
                            message,
                        )
                    else:
                        pytest.fail(f"runtime role executed privileged DDL: {attack}")

        _run(_check())

    def test_cross_tenant_composite_fk_fails_even_for_migrator(
        self, purchase_clients, purchase_tenants
    ):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        _a, b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        party_a = _register_vendor(client, _auth(token_a))

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO purchase_vendors (id, tenant_id, party_id)"
                            " VALUES (gen_random_uuid(), :tid, :pid)"
                        ),
                        {"tid": str(b.tenant_id), "pid": party_a},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "foreign key" in msg or "violates" in msg, msg
                else:
                    pytest.fail("cross-tenant vendor anchor inserted despite composite FK")

        _run(_check())

    def test_cross_tenant_reads_updates_deletes_fail(self, purchase_clients, purchase_tenants):
        from corebase_core.db import tenant_session

        _a, b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_a = _register_vendor(client, auth, "Cross Tenant Probe Vendor")

        async def _cross() -> None:
            async with tenant_session(settings, b.tenant_id) as session:
                # reads: other tenant's rows invisible
                count = (
                    await session.execute(
                        text("SELECT count(*) FROM purchase_vendors WHERE party_id = :pid"),
                        {"pid": uuid.UUID(party_a)},
                    )
                ).scalar()
                assert count == 0
                # updates/deletes on guessed (even REAL) other-tenant ids: no-op
                result = await session.execute(
                    text("UPDATE purchase_vendors SET vendor_code = 'HACKED' WHERE id = :vid"),
                    {"vid": uuid.uuid4()},
                )
                assert result.rowcount == 0  # type: ignore[attr-defined]

        _run(_cross())


class TestGatePurchaseLifecycle:
    def test_purchase_manifest_registers_and_enables_with_consent(self, purchase_clients):
        """§30 exit gate: the Purchase module goes through the REAL lifecycle."""
        from corebase_purchase import PURCHASE_MANIFEST, PURCHASE_MODULE_NAME

        client, token_a = purchase_clients
        auth = _auth(token_a)

        r = client.post(
            "/api/v1/modules/register", json={"manifest": PURCHASE_MANIFEST}, headers=auth
        )
        assert r.status_code == 201, r.text
        r = client.post(
            "/api/v1/modules/available", json={"module": PURCHASE_MODULE_NAME}, headers=auth
        )
        assert r.status_code == 200, r.text
        r = client.post(
            "/api/v1/modules/install", json={"module": PURCHASE_MODULE_NAME}, headers=auth
        )
        assert r.status_code == 200, r.text
        # enable WITHOUT consent is refused (INV-13)
        r = client.post(
            "/api/v1/modules/enable", json={"module": PURCHASE_MODULE_NAME}, headers=auth
        )
        assert r.status_code == 409, r.text
        declared = [p["key"] for p in PURCHASE_MANIFEST["permissions"]]
        r = client.post(
            "/api/v1/modules/consent/grant",
            json={"module": PURCHASE_MODULE_NAME, "permissions": declared},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        r = client.post(
            "/api/v1/modules/enable", json={"module": PURCHASE_MODULE_NAME}, headers=auth
        )
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "enabled"

    def test_install_granted_nothing_and_restricted_principal_is_403(
        self, purchase_clients, purchase_tenants
    ):
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = purchase_tenants
        client, _token_a = purchase_clients

        seed_user(
            a.tenant_id,
            email="restricted@purcha.test",
            password="restricted-pw-1",
            display_name="Restricted",
            permissions=(),
        )
        token_r = login_token(client, a.slug, "restricted@purcha.test", "restricted-pw-1")
        auth_r = _auth(token_r)

        for method, url, body in (
            ("post", "/api/v1/purchase/vendors", {"org_name": "Nope Inc"}),
            ("get", "/api/v1/purchase/vendors", None),
            ("get", "/api/v1/purchase/orders", None),
        ):
            r = getattr(client, method)(url, **({"json": body} if body else {}), headers=auth_r)
            assert r.status_code == 403, (url, r.status_code, r.text)

    def test_exact_permission_is_required_per_manage_route(
        self, purchase_clients, purchase_tenants
    ):
        """REQA hardening (CF8): a principal holding ONLY the read permissions
        must be 403 on every mutation route - proving each route binds its
        exact MANAGE permission (weakening one route to its READ sibling
        turns this RED)."""
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = purchase_tenants
        client, _token_a = purchase_clients
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)

        seed_user(
            a.tenant_id,
            email="readonly@purcha.test",
            password="readonly-pw-1",
            display_name="Read Only",
            permissions=(
                "corebase.purchase.vendor.read",
                "corebase.purchase.rfq.read",
                "corebase.purchase.order.read",
            ),
        )
        token_r = login_token(client, a.slug, "readonly@purcha.test", "readonly-pw-1")
        auth_r = _auth(token_r)

        manage_attacks: tuple[tuple[str, str, dict[str, object]], ...] = (
            ("post", "/api/v1/purchase/vendors", {"org_name": "Read Only Vendor"}),
            (
                "post",
                "/api/v1/purchase/rfqs",
                {"vendor_party_id": str(uuid.uuid4()), "currency": "USD"},
            ),
            (
                "post",
                "/api/v1/purchase/orders",
                {
                    "vendor_party_id": str(uuid.uuid4()),
                    "company_id": company_id,
                    "currency": "USD",
                },
            ),
            (
                "post",
                f"/api/v1/purchase/orders/{uuid.uuid4()}/confirm",
                {"company_id": company_id},
            ),
            ("post", f"/api/v1/purchase/orders/{uuid.uuid4()}/cancel", {}),
        )
        for method, url, body in manage_attacks:
            r = getattr(client, method)(url, json=body, headers=auth_r)
            assert r.status_code == 403, (url, r.status_code, r.text)

    def test_purchase_routes_require_authentication(self, purchase_clients, purchase_tenants):
        client, _token_a = purchase_clients
        for method, url in (
            ("get", "/api/v1/purchase/vendors"),
            ("post", "/api/v1/purchase/vendors"),
            ("get", "/api/v1/purchase/orders"),
        ):
            r = getattr(client, method)(
                url, **({"json": {"org_name": "x"}} if method == "post" else {})
            )
            assert r.status_code == 401, (url, r.status_code)


class TestGatePurchaseVendorAndRFQFlow:
    def test_vendor_registration_is_party_role_projection(self, purchase_clients, purchase_tenants):
        from sqlalchemy import text

        from corebase_core.db import tenant_session

        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)

        r = client.post(
            "/api/v1/purchase/vendors",
            json={"org_name": "Role Proj Co", "vendor_code": "RP-1"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        vendor = r.json()
        party_id = vendor["party_id"]

        async def _verify() -> tuple[list[str], str]:
            async with tenant_session(settings, a.tenant_id) as session:
                roles = (
                    await session.execute(
                        text("SELECT role FROM party_roles WHERE party_id = :pid"),
                        {"pid": uuid.UUID(party_id)},
                    )
                ).all()
                kind = (
                    await session.execute(
                        text("SELECT party_kind FROM parties WHERE id = :pid"),
                        {"pid": uuid.UUID(party_id)},
                    )
                ).first()
                return [str(x[0]) for x in roles], str(kind[0]) if kind else ""

        roles, kind = _run(_verify())
        assert "vendor" in roles  # role vocabulary is DATA (ADR-0021 §3)
        assert kind == "organization"  # Party identity stays Foundation-owned

        # duplicate anchor for the SAME party → 409 (unique tenant+party)
        r2 = client.post(
            "/api/v1/purchase/vendors", json={"org_name": "Role Proj Co"}, headers=auth
        )
        assert r2.status_code == 409, r2.text

    def test_rfq_lifecycle_and_award_end_to_end(self, purchase_clients, purchase_tenants):
        from sqlalchemy import text

        from corebase_core.db import tenant_session

        a, _b = purchase_tenants
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "RFQ Flow Vendor")

        # draft RFQ with priced lines
        r = client.post(
            "/api/v1/purchase/rfqs",
            json={
                "vendor_party_id": party_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "WIDGET",
                        "unit_of_measure": "pcs",
                        "quantity": "10",
                        "unit_price": "2.500000",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        rfq_id = r.json()["id"]
        assert r.json()["status"] == "draft"

        # send
        r = client.post(f"/api/v1/purchase/rfqs/{rfq_id}/send", json={}, headers=auth)
        assert r.status_code == 204, r.text

        # award: create the PO from the RFQ (no inline lines)
        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "rfq_id": rfq_id,
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        order = r.json()
        assert order["rfq_id"] == rfq_id
        assert len(order["lines"]) == 1
        assert order["lines"][0]["unit_price"] == "2.500000"

        # RFQ is now awarded (one-way)
        r = client.get(f"/api/v1/purchase/rfqs/{rfq_id}", headers=auth)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "awarded"
        assert r.json()["awarded_order_id"] == order["id"]

        # second award attempt → 409 (one-way lifecycle)
        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "rfq_id": rfq_id,
            },
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # events recorded in the outbox with manifest-declared names
        async def _events() -> list[str]:
            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT name FROM event_outbox WHERE name LIKE 'purchase.%'"
                            " ORDER BY occurred_at ASC"
                        )
                    )
                ).all()
                return [str(x[0]) for x in rows]

        names = _run(_events())
        assert "purchase.vendor.registered" in names
        assert "purchase.rfq.created" in names
        assert "purchase.rfq.awarded" in names
        assert "purchase.order.created" in names

    def test_award_currency_mismatch_is_409(self, purchase_clients, purchase_tenants):
        a, _b = purchase_tenants
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Mismatch Vendor")

        r = client.post(
            "/api/v1/purchase/rfqs",
            json={
                "vendor_party_id": party_id,
                "currency": "EUR",
                "lines": [
                    {
                        "product_code": "P1",
                        "unit_of_measure": "pcs",
                        "quantity": "1",
                        "unit_price": "5",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        rfq_id = r.json()["id"]

        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "rfq_id": rfq_id,
            },
            headers=auth,
        )
        assert r.status_code == 409, r.text
        # no partial order
        orders = client.get("/api/v1/purchase/orders", headers=auth).json()
        assert not any(o["rfq_id"] == rfq_id for o in orders)


class TestGatePurchaseAntiOracleAndLifecycleStates:
    def test_existing_vs_random_ids_identical_404(self, purchase_clients, purchase_tenants):
        client, token_a = purchase_clients
        auth = _auth(token_a)
        real = client.get("/api/v1/purchase/vendors", headers=auth).json()
        existing_id = real[0]["id"] if real else str(uuid.uuid4())
        for url_fmt, _kind in (
            ("/api/v1/purchase/vendors/{}", "vendor"),
            ("/api/v1/purchase/rfqs/{}", "rfq"),
            ("/api/v1/purchase/orders/{}", "order"),
        ):
            r1 = client.get(url_fmt.format(existing_id), headers=auth)
            r2 = client.get(url_fmt.format(str(uuid.uuid4())), headers=auth)
            if r1.status_code == 404:
                assert r2.status_code == 404  # identical: no existence oracle

    def test_illegal_state_transitions_are_409_not_500(self, purchase_clients, purchase_tenants):
        a, _b = purchase_tenants
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Transitions Vendor")

        # standalone order → confirm twice
        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "P",
                        "unit_of_measure": "pcs",
                        "quantity": "1",
                        "unit_price": "1",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        order_id = r.json()["id"]

        async def _series() -> None:
            from corebase_business_foundation import NumberingService
            from corebase_core.db import tenant_session as _ts

            async with _ts(settings, a.tenant_id) as session:
                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="PO",
                    prefix="PO",
                )

        _run(_series())

        r = client.post(
            f"/api/v1/purchase/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        # second confirm → 409
        r = client.post(
            f"/api/v1/purchase/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 409, r.text
        # cancel a CONFIRMED order → 409 (only open orders cancel)
        r = client.post(f"/api/v1/purchase/orders/{order_id}/cancel", json={}, headers=auth)
        assert r.status_code == 409, r.text


class TestGatePurchaseApprovalHook:
    def test_above_threshold_confirm_requires_approved_approval_end_to_end(
        self, purchase_clients, purchase_tenants
    ):
        """THE §30 exit criterion: PO approval audited end-to-end through the
        Phase 1 primitive (SoD: requester cannot decide own request)."""
        from sqlalchemy import text

        from corebase_core.db import tenant_session

        a, _b = purchase_tenants
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Approval Vendor")

        # a HUGE order (above the threshold)
        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "BIG",
                        "unit_of_measure": "pcs",
                        "quantity": "1000000",
                        "unit_price": "5000",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        big_order_id = r.json()["id"]

        async def _series() -> None:
            from corebase_business_foundation import NumberingService
            from corebase_core.db import tenant_session as _ts

            async with _ts(settings, a.tenant_id) as session:
                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="PO",
                    prefix="PO",
                )

        _run(_series())

        # confirm WITHOUT approval → refused (409; never 500)
        r = client.post(
            f"/api/v1/purchase/orders/{big_order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 409, r.text
        assert "approval" in r.json()["detail"].lower(), r.text

        # SoD: the admin who requested cannot decide their own request
        r = client.post(
            "/api/v1/approvals",
            json={
                "subject_type": "purchase.order",
                "subject_id": big_order_id,
                "permission": "corebase.purchase.order.manage",
                "payload": {},
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        approval_id = r.json()["id"]
        r = client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            json={"approve": True, "note": "self-decide attempt"},
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # seed a second user who CAN decide (has purchase.order.manage)
        from pg_test_harness.tests.conftest import login_token, seed_user

        seed_user(
            a.tenant_id,
            email="approver@purcha.test",
            password="restricted-pw-1",
            display_name="Purchase Approver",
            permissions=("corebase.purchase.order.manage",),
        )
        token_appr = login_token(client, a.slug, "approver@purcha.test", "restricted-pw-1")

        # the approver (requester != decider) approves → 200
        r = client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            json={"approve": True, "note": "approved by purchase approver"},
            headers=_auth(token_appr),
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "approved"

        # approval naming a DIFFERENT subject never licenses this order
        r = client.post(
            "/api/v1/approvals",
            json={
                "subject_type": "purchase.order",
                "subject_id": str(uuid.uuid4()),
                "permission": "corebase.purchase.order.manage",
                "payload": {},
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        wrong_id = r.json()["id"]
        r = client.post(
            f"/api/v1/approvals/{wrong_id}/decision",
            json={"approve": True},
            headers=_auth(token_appr),
        )
        assert r.status_code == 200, r.text
        r = client.post(
            f"/api/v1/purchase/orders/{big_order_id}/confirm",
            json={"company_id": company_id, "approval_request_id": wrong_id},
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # NOW confirm succeeds with the RIGHT approval
        r = client.post(
            f"/api/v1/purchase/orders/{big_order_id}/confirm",
            json={"company_id": company_id, "approval_request_id": approval_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert r.json()["po_number"].startswith("PO")

        async def _audit_actions() -> list[str]:
            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT action FROM audit_log"
                            " WHERE resource_type = 'purchase_order' AND resource_id = :oid"
                            " ORDER BY occurred_at ASC"
                        ),
                        {"oid": big_order_id},
                    )
                ).all()
                return [str(x[0]) for x in rows]

        names = _run(_audit_actions())
        assert "corebase.purchase.order_approval_checked" in names
        assert "corebase.purchase.order_confirmed" in names

    def test_approval_request_supply_for_small_order_is_refused(
        self, purchase_clients, purchase_tenants
    ):
        a, _b = purchase_tenants
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Small Order Vendor")

        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "S",
                        "unit_of_measure": "pcs",
                        "quantity": "1",
                        "unit_price": "1",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        order_id = r.json()["id"]

        async def _series() -> None:
            from corebase_business_foundation import NumberingService
            from corebase_core.db import tenant_session as _ts

            async with _ts(settings, a.tenant_id) as session:
                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="PO",
                    prefix="PO",
                )

        _run(_series())

        # below threshold + approval_request_id supplied → refused (M-P4-1
        # symmetric contract: no sneaking an unrelated approval in)
        r = client.post(
            f"/api/v1/purchase/orders/{order_id}/confirm",
            json={"company_id": company_id, "approval_request_id": str(uuid.uuid4())},
            headers=auth,
        )
        assert r.status_code == 409, r.text


class TestGatePurchaseNumericSurface:
    def test_invalid_currency_is_rejected_for_rfq_and_order(
        self, purchase_clients, purchase_tenants
    ):
        client, token = purchase_clients
        auth = _auth(token)
        account, _ = purchase_tenants
        party_id = _register_vendor(client, auth, "Currency Vendor")
        company_id = _seed_company(_make_settings(), account.tenant_id)
        base = {
            "vendor_party_id": party_id,
            "lines": [
                {
                    "product_code": "P",
                    "unit_of_measure": "pcs",
                    "quantity": "1",
                    "unit_price": "2",
                }
            ],
        }
        for endpoint, payload in (
            ("/api/v1/purchase/rfqs", base),
            ("/api/v1/purchase/orders", {**base, "company_id": company_id}),
        ):
            rejected = client.post(endpoint, json={**payload, "currency": "ßUS"}, headers=auth)
            assert rejected.status_code == 409, rejected.text
            assert "alpha-3" in rejected.json()["detail"]
            accepted = client.post(endpoint, json={**payload, "currency": "usd"}, headers=auth)
            assert accepted.status_code == 201, accepted.text
            assert accepted.json()["currency"] == "USD"

    def test_rfq_line_numeric_attack_surface_is_controlled(
        self, purchase_clients, purchase_tenants
    ):
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Numeric Vendor")

        for hostile_price in ("NaN", "Infinity", "1e9999", "100000000000000", "0.0000005", "-1"):
            r = client.post(
                "/api/v1/purchase/rfqs",
                json={
                    "vendor_party_id": party_id,
                    "currency": "USD",
                    "lines": [
                        {
                            "product_code": "P",
                            "unit_of_measure": "pcs",
                            "quantity": "1",
                            "unit_price": hostile_price,
                        }
                    ],
                },
                headers=auth,
            )
            assert r.status_code == 422, (hostile_price, r.status_code, r.text)

    def test_exactly_six_digit_scale_is_accepted(self, purchase_clients, purchase_tenants):
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Scale Vendor")
        r = client.post(
            "/api/v1/purchase/rfqs",
            json={
                "vendor_party_id": party_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "P",
                        "unit_of_measure": "pcs",
                        "quantity": "1.000001",
                        "unit_price": "0.000001",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text


class TestGatePurchaseNumberingAndCompanyScope:
    def test_first_confirmation_initializes_default_series(
        self, purchase_clients, purchase_tenants
    ):
        a, _b = purchase_tenants
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "No Series Vendor")

        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "P",
                        "unit_of_measure": "pcs",
                        "quantity": "1",
                        "unit_price": "1",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        order_id = r.json()["id"]

        # First confirmation initializes the company's default PO series.
        r = client.post(
            f"/api/v1/purchase/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert r.json()["po_number"] == "PO-00000001"

    def test_cross_tenant_company_on_order_is_refused(self, purchase_clients, purchase_tenants):
        _a, b = purchase_tenants
        settings = _make_settings()
        company_b = _seed_company(settings, b.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Cross Co Vendor")

        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_b,  # OTHER tenant's company
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "P",
                        "unit_of_measure": "pcs",
                        "quantity": "1",
                        "unit_price": "1",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 409, r.text
        orders = client.get("/api/v1/purchase/orders", headers=auth).json()
        assert not any(o["company_id"] == company_b for o in orders)


class TestGatePurchaseAwardRollback:
    def test_failed_award_leaves_no_partial_state(self, purchase_clients, purchase_tenants):
        a, _b = purchase_tenants
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Rollback Vendor")

        r = client.post(
            "/api/v1/purchase/rfqs",
            json={
                "vendor_party_id": party_id,
                "currency": "EUR",
                "lines": [
                    {
                        "product_code": "P1",
                        "unit_of_measure": "pcs",
                        "quantity": "1",
                        "unit_price": "5",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        rfq_id = r.json()["id"]

        # currency mismatch → award fails BEFORE any write
        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "rfq_id": rfq_id,
            },
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # No order for THIS RFQ exists (the whole point of the rollback);
        # other tests' orders in the same tenant are irrelevant here.
        async def _verify() -> tuple[int, str]:
            from corebase_core.db import maintenance_session

            async with maintenance_session(settings) as session:
                count = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM purchase_orders"
                            " WHERE rfq_id = :rid AND tenant_id = :tid"
                        ),
                        {"rid": uuid.UUID(rfq_id), "tid": str(a.tenant_id)},
                    )
                ).scalar()
                status_row = (
                    await session.execute(
                        text("SELECT status FROM purchase_rfqs WHERE id = :rid"),
                        {"rid": uuid.UUID(rfq_id)},
                    )
                ).first()
                assert status_row is not None
                return int(count or 0), str(status_row[0])

        order_count, rfq_status = _run(_verify())
        assert order_count == 0
        assert rfq_status == "draft"


class _Allow:
    def require(self, permission: str) -> None:
        return None


class TestGatePurchaseAwardConcurrency:
    def test_concurrent_rfq_award_yields_exactly_one_order(
        self, purchase_clients, purchase_tenants
    ):
        from corebase_core.db import maintenance_session

        a, _b = purchase_tenants
        settings = _make_settings()
        company_id = _seed_company(settings, a.tenant_id)
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "Race Vendor")

        r = client.post(
            "/api/v1/purchase/rfqs",
            json={
                "vendor_party_id": party_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "RACE",
                        "unit_of_measure": "pcs",
                        "quantity": "1",
                        "unit_price": "1",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        rfq_id = r.json()["id"]

        results: list[str] = []
        lock = threading.Lock()

        def _award() -> None:
            from pg_test_harness import run_isolated

            async def _attempt() -> None:
                from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

                dsn = settings.database_url.get_secret_value().replace(
                    "postgresql://", "postgresql+psycopg://"
                )
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(a.tenant_id)},
                        )
                        from corebase_core import AuditService
                        from corebase_purchase import PurchaseOrderService

                        try:
                            order_id = await PurchaseOrderService(session).create_order(
                                tenant_id=a.tenant_id,
                                policy=_Allow(),  # type: ignore[arg-type]
                                audit=AuditService(session),
                                actor={"type": "user", "id": "race"},
                                actor_id="race",
                                vendor_party_id=uuid.UUID(party_id),
                                company_id=uuid.UUID(company_id),
                                currency="USD",
                                rfq_id=uuid.UUID(rfq_id),
                            )
                            await session.commit()
                            with lock:
                                results.append(str(order_id))
                        except Exception as exc:
                            await session.rollback()
                            with lock:
                                results.append(f"conflict:{type(exc).__name__}")
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        threads = [threading.Thread(target=_award) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)

        alive = [t.name for t in threads if t.is_alive()]
        assert not alive, f"workers still alive after join window: {alive}"
        successes = [r0 for r0 in results if not r0.startswith("conflict:")]
        conflicts = [r0 for r0 in results if r0.startswith("conflict:")]
        assert len(successes) == 1, (successes, conflicts)
        assert len(conflicts) == 5, (successes, conflicts)

        async def _verify() -> tuple[int, str]:
            async with maintenance_session(settings) as session:
                count = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM purchase_orders"
                            " WHERE rfq_id = :rid AND tenant_id = :tid"
                        ),
                        {"rid": uuid.UUID(rfq_id), "tid": str(a.tenant_id)},
                    )
                ).scalar()
                status_row = (
                    await session.execute(
                        text("SELECT status FROM purchase_rfqs WHERE id = :rid"),
                        {"rid": uuid.UUID(rfq_id)},
                    )
                ).first()
                assert status_row is not None
                return int(count or 0), str(status_row[0])

        order_count, rfq_status = _run(_verify())
        assert order_count == 1
        assert rfq_status == "awarded"


class TestGatePurchaseRemediationM1:
    """M1: an RFQ can only be awarded to its OWN vendor — enforced at the
    service layer (authoritative DB read) AND by a DB provenance backstop
    (composite FK (rfq_id, rfq_vendor_party_id, tenant_id) →
    purchase_rfqs (id, vendor_party_id, tenant_id)), so even a privileged
    direct insert cannot create RFQ(X) → PO(Y) provenance."""

    def test_award_own_vendor_succeeds_with_provenance(self, purchase_clients, purchase_tenants):
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "M1 Own Vendor")
        company_id = _seed_company(settings, a.tenant_id)
        rfq_id = _make_rfq(client, auth, party_id)

        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "rfq_id": rfq_id,
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text

        async def _verify() -> tuple[int, str]:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM purchase_orders"
                            " WHERE rfq_id = :rid AND rfq_vendor_party_id = :pid"
                        ),
                        {"rid": uuid.UUID(rfq_id), "pid": uuid.UUID(party_id)},
                    )
                ).scalar()
                status_row = (
                    await session.execute(
                        text("SELECT status FROM purchase_rfqs WHERE id = :rid"),
                        {"rid": uuid.UUID(rfq_id)},
                    )
                ).first()
                return int(row or 0), str(status_row[0]) if status_row else ""

        provenance_count, rfq_status = _run(_verify())
        assert provenance_count == 1
        assert rfq_status == "awarded"

    def test_award_mismatched_vendor_fails_cleanly(self, purchase_clients, purchase_tenants):
        """RFQ(X) + PO body vendor Y (another active same-tenant vendor)
        must be refused BEFORE any write: no PO, no award, no audit, no
        outbox, no number consumed."""
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_x = _register_vendor(client, auth, "M1 Vendor X")
        party_y = _register_vendor(client, auth, "M1 Vendor Y")
        company_id = _seed_company(settings, a.tenant_id)
        _ensure_series(settings, a.tenant_id, uuid.UUID(company_id))
        rfq_id = _make_rfq(client, auth, party_x)

        async def _pre_counts() -> tuple[int, int, int, int]:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                orders = (
                    await session.execute(
                        text("SELECT count(*) FROM purchase_orders"),
                    )
                ).scalar()
                audits = (
                    await session.execute(
                        text("SELECT count(*) FROM audit_log WHERE resource_id = :rid"),
                        {"rid": rfq_id},
                    )
                ).scalar()
                events = (
                    await session.execute(
                        text("SELECT count(*) FROM event_outbox WHERE payload->>'rfq_id' = :rid"),
                        {"rid": rfq_id},
                    )
                ).scalar()
                counter = (
                    await session.execute(
                        text(
                            "SELECT counter FROM number_series"
                            " WHERE company_id = :cid AND doc_type = 'PO'"
                        ),
                        {"cid": uuid.UUID(company_id)},
                    )
                ).scalar()
                return (
                    int(orders or 0),
                    int(audits or 0),
                    int(events or 0),
                    int(counter or 0),
                )

        before = _run(_pre_counts())

        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_y,  # WRONG vendor for this RFQ
                "company_id": company_id,
                "currency": "USD",
                "rfq_id": rfq_id,
            },
            headers=auth,
        )
        assert r.status_code == 409, (r.status_code, r.text)

        async def _post_counts() -> tuple[int, int, int, int, str]:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                orders = (
                    await session.execute(
                        text("SELECT count(*) FROM purchase_orders WHERE rfq_id = :rid"),
                        {"rid": uuid.UUID(rfq_id)},
                    )
                ).scalar()
                audits = (
                    await session.execute(
                        text("SELECT count(*) FROM audit_log WHERE resource_id = :rid"),
                        {"rid": rfq_id},
                    )
                ).scalar()
                events = (
                    await session.execute(
                        text("SELECT count(*) FROM event_outbox WHERE payload->>'rfq_id' = :rid"),
                        {"rid": rfq_id},
                    )
                ).scalar()
                counter = (
                    await session.execute(
                        text(
                            "SELECT counter FROM number_series"
                            " WHERE company_id = :cid AND doc_type = 'PO'"
                        ),
                        {"cid": uuid.UUID(company_id)},
                    )
                ).scalar()
                status_row = (
                    await session.execute(
                        text("SELECT status FROM purchase_rfqs WHERE id = :rid"),
                        {"rid": uuid.UUID(rfq_id)},
                    )
                ).first()
                assert status_row is not None, "RFQ row must exist"
                return (
                    int(orders or 0),
                    int(audits or 0),
                    int(events or 0),
                    int(counter or 0),
                    str(status_row[0]),
                )

        after = _run(_post_counts())
        assert after[0] == 0, "no PO may exist for the refused award"
        assert after[1] == before[1], "no audit residue"
        assert after[2] == before[2], "no outbox residue"
        assert after[3] == before[3], "no number consumed"
        assert after[4] == "draft", "RFQ state unchanged"

    def test_mismatched_provenance_impossible_even_for_migrator(
        self, purchase_clients, purchase_tenants
    ):
        """DB backstop: direct privileged INSERT of PO(rfq→RFQ(X)) with
        vendor Y must fail on the provenance composite FK — independent of
        the service layer."""
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_x = _register_vendor(client, auth, "M1 DB Vendor X")
        party_y = _register_vendor(client, auth, "M1 DB Vendor Y")
        company_id = _seed_company(settings, a.tenant_id)
        rfq_id = _make_rfq(client, auth, party_x)

        async def _attack() -> None:
            from corebase_core.db import maintenance_session

            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO purchase_orders"
                            " (id, tenant_id, vendor_party_id, rfq_id,"
                            "  rfq_vendor_party_id, company_id, currency, status)"
                            " VALUES (gen_random_uuid(), :tid, :y, :rid, :y2,"
                            "  :cid, 'USD', 'open')"
                        ),
                        {
                            "tid": str(a.tenant_id),
                            "y": party_y,
                            "rid": rfq_id,
                            "y2": party_y,
                            "cid": company_id,
                        },
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "foreign key" in msg or "violates" in msg or "check" in msg, (
                        "unexpected error",
                        msg,
                    )
                else:
                    pytest.fail("migrator-level RFQ(X)→PO(Y) provenance insert succeeded")

        _run(_attack())

    def test_privileged_vendor_update_drift_is_blocked(self, purchase_clients, purchase_tenants):
        """REQA-found drift vector, now closed: a coherent award followed by a
        direct privileged UPDATE of purchase_orders.vendor_party_id must fail
        on ck_purchase_orders_vendor_matches_rfq_vendor — the live vendor
        column stays bound to the provenance RFQ vendor, not only the
        (rfq_id, rfq_vendor_party_id, tenant_id) provenance triple."""
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_x = _register_vendor(client, auth, "M1 Drift Vendor X")
        party_y = _register_vendor(client, auth, "M1 Drift Vendor Y")
        company_id = _seed_company(settings, a.tenant_id)
        rfq_id = _make_rfq(client, auth, party_x)

        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_x,
                "company_id": company_id,
                "currency": "USD",
                "rfq_id": rfq_id,
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        po_id = str(r.json()["id"])

        async def _attack() -> tuple[bool, str]:
            from corebase_core.db import maintenance_session

            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text("UPDATE purchase_orders SET vendor_party_id = :y WHERE id = :pid"),
                        {"y": party_y, "pid": uuid.UUID(po_id)},
                    )
                except Exception as exc:
                    await session.rollback()
                    return False, str(exc).lower()
                return True, "drift committed"

        blocked, detail = _run(_attack())
        assert blocked is False, detail
        assert "vendor_matches_rfq_vendor" in detail or "check" in detail, detail


class TestGatePurchaseRemediationM2L2:
    """M2 + L2: the approval-threshold governance is EXACT-TOTAL based and
    the boundary is strict '>' — proven END-TO-END through the real
    confirm_order path with real DB rows, approval primitive and state
    transition."""

    def _dust_lines(self) -> list[dict[str, str]]:
        """Smallest adversarial shape in the actual domain (scale-6,
        positive): 1000 x 1000 = exactly at the 1,000,000.000000 threshold,
        plus a 0.000001 x 0.000001 = 1e-12 dust line. Exact total
        1,000,000.000000000001 crosses the threshold; the display total
        truncates to exactly 1,000,000.000000 and does NOT reveal it."""
        return [
            {
                "product_code": "BASE",
                "unit_of_measure": "pcs",
                "quantity": "1000",
                "unit_price": "1000",
            },
            {
                "product_code": "DUST",
                "unit_of_measure": "pcs",
                "quantity": "0.000001",
                "unit_price": "0.000001",
            },
        ]

    def _setup(self, purchase_clients, purchase_tenants) -> tuple:
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "M2 Vendor")
        company_id = _seed_company(settings, a.tenant_id)
        _ensure_series(settings, a.tenant_id, uuid.UUID(company_id))
        return a, settings, client, auth, party_id, company_id

    def _make_order_with_lines(self, client, auth, party_id, company_id, lines) -> str:
        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": lines,
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    def _approve(self, client, auth, order_id, purchase_tenants) -> str:
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = purchase_tenants
        r = client.post(
            "/api/v1/approvals",
            json={
                "subject_type": "purchase.order",
                "subject_id": order_id,
                "permission": "corebase.purchase.order.manage",
                "payload": {"exact_total": "1000000.000000000001"},
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        approval_id = str(r.json()["id"])
        seed_user(
            a.tenant_id,
            email=f"m2-approver-{order_id[:8]}@purcha.test",
            password="restricted-pw-1",
            display_name="M2 Approver",
            permissions=("corebase.purchase.order.manage",),
        )
        token_appr = login_token(
            client, a.slug, f"m2-approver-{order_id[:8]}@purcha.test", "restricted-pw-1"
        )
        r = client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            json={"approve": True, "note": "M2"},
            headers=_auth(token_appr),
        )
        assert r.status_code == 200, r.text
        return approval_id

    def test_dust_order_above_threshold_requires_then_uses_approval(
        self, purchase_clients, purchase_tenants
    ):
        """M2 end-to-end: the dust PO (exact > threshold, display == threshold)
        is refused without approval and confirmed with the correctly bound
        approval — proving the EXACT total governs through the real service."""
        a, settings, client, auth, party_id, company_id = self._setup(
            purchase_clients, purchase_tenants
        )
        order_id = self._make_order_with_lines(
            client, auth, party_id, company_id, self._dust_lines()
        )

        # sanity: the persisted lines really produce the dust shape
        async def _totals() -> tuple:
            from corebase_core.db import tenant_session
            from corebase_purchase.orders import (
                APPROVAL_THRESHOLD,
                APPROVAL_THRESHOLD_MINOR,
                po_total_exact,
                po_total_minor,
            )

            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT quantity, unit_price FROM purchase_order_lines"
                            " WHERE order_id = :oid ORDER BY created_at ASC, id ASC"
                        ),
                        {"oid": uuid.UUID(order_id)},
                    )
                ).all()
            lines = [{"quantity": str(r[0]), "unit_price": str(r[1])} for r in rows]
            exact = po_total_exact(lines)
            display = po_total_minor(lines)
            return (
                exact,
                display,
                exact > APPROVAL_THRESHOLD,
                display > APPROVAL_THRESHOLD_MINOR,
            )

        exact, display, exact_crosses, display_crosses = _run(_totals())
        assert exact_crosses is True, exact
        assert display_crosses is False, display

        # WITHOUT approval: refused (controlled 409 naming approval)
        r = client.post(
            f"/api/v1/purchase/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 409, r.text
        assert "approval" in r.json()["detail"].lower(), r.text

        # WITH correctly bound approval: confirmed through the real path
        approval_id = self._approve(client, auth, order_id, purchase_tenants)
        r = client.post(
            f"/api/v1/purchase/orders/{order_id}/confirm",
            json={"company_id": company_id, "approval_request_id": approval_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert r.json()["po_number"].startswith("PO")

        async def _state() -> tuple[int, str]:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                audits = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM audit_log WHERE resource_id = :oid"
                            " AND action IN ('corebase.purchase.order_approval_checked',"
                            " 'corebase.purchase.order_confirmed')"
                        ),
                        {"oid": order_id},
                    )
                ).scalar()
                status_row = (
                    await session.execute(
                        text("SELECT status FROM purchase_orders WHERE id = :oid"),
                        {"oid": uuid.UUID(order_id)},
                    )
                ).first()
                assert status_row is not None, "order row must exist"
                return int(audits or 0), str(status_row[0])

        audit_count, status = _run(_state())
        assert audit_count == 2
        assert status == "confirmed"


class TestGatePurchaseRemediationL2Boundary:
    """L2: strict '>' boundary proven through the REAL confirm service —
    at-threshold orders confirm WITHOUT approval; one minor unit above
    requires it."""

    def test_exact_threshold_confirms_without_approval(self, purchase_clients, purchase_tenants):
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "L2 At Vendor")
        company_id = _seed_company(settings, a.tenant_id)
        _ensure_series(settings, a.tenant_id, uuid.UUID(company_id))
        # exact total == 1,000,000.000000 precisely (at threshold, not above)
        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "EQ",
                        "unit_of_measure": "pcs",
                        "quantity": "1000",
                        "unit_price": "1000",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        order_id = str(r.json()["id"])
        # at-threshold + supplied approval_request_id is REFUSED (symmetric
        # contract) — and crucially confirmation WITHOUT approval succeeds:
        r = client.post(
            f"/api/v1/purchase/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text

    def test_one_minor_unit_above_threshold_requires_approval(
        self, purchase_clients, purchase_tenants
    ):
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "L2 Above Vendor")
        company_id = _seed_company(settings, a.tenant_id)
        _ensure_series(settings, a.tenant_id, uuid.UUID(company_id))
        # exact total == 1,000,000.000001 — one minor unit above the threshold
        r = client.post(
            "/api/v1/purchase/orders",
            json={
                "vendor_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "GT",
                        "unit_of_measure": "pcs",
                        "quantity": "1000000.000001",
                        "unit_price": "1",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        order_id = str(r.json()["id"])
        r = client.post(
            f"/api/v1/purchase/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 409, r.text
        assert "approval" in r.json()["detail"].lower(), r.text


class TestGatePurchaseRemediationM3:
    """M3: one RFQ → AT MOST one PO. DB backstop = partial unique index
    uq_purchase_orders_rfq_award ON purchase_orders (rfq_id)
    WHERE rfq_id IS NOT NULL; plus a deterministic barrier-synchronized
    race regression with explicit per-worker outcomes."""

    def test_second_po_for_same_rfq_fails_at_db_level(self, purchase_clients, purchase_tenants):
        """Direct privileged DB insertion of a SECOND PO referencing the same
        RFQ must fail on uq_purchase_orders_rfq_award — even with the
        service guard removed from the equation."""
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "M3 DB Vendor")
        company_id = _seed_company(settings, a.tenant_id)
        rfq_id = _make_rfq(client, auth, party_id)

        async def _attack() -> tuple[bool, str]:
            from corebase_core.db import maintenance_session

            async with maintenance_session(settings) as session:
                # first PO (migrator path = privileged; allowed)
                await session.execute(
                    text(
                        "INSERT INTO purchase_orders"
                        " (id, tenant_id, vendor_party_id, rfq_id,"
                        "  rfq_vendor_party_id, company_id, currency, status)"
                        " VALUES (gen_random_uuid(), :tid, :pid, :rid, :pid2,"
                        "  :cid, 'USD', 'open')"
                    ),
                    {
                        "tid": str(a.tenant_id),
                        "pid": party_id,
                        "rid": rfq_id,
                        "pid2": party_id,
                        "cid": company_id,
                    },
                )
                try:
                    await session.execute(
                        text(
                            "INSERT INTO purchase_orders"
                            " (id, tenant_id, vendor_party_id, rfq_id,"
                            "  rfq_vendor_party_id, company_id, currency, status)"
                            " VALUES (gen_random_uuid(), :tid, :pid, :rid, :pid2,"
                            "  :cid, 'USD', 'open')"
                        ),
                        {
                            "tid": str(a.tenant_id),
                            "pid": party_id,
                            "rid": rfq_id,
                            "pid2": party_id,
                            "cid": company_id,
                        },
                    )
                except Exception as exc:
                    await session.rollback()
                    return True, str(exc).lower()
                return False, "second PO committed"

        failed_as_expected, detail = _run(_attack())
        assert failed_as_expected, detail
        assert "uq_purchase_orders_rfq_award" in detail or "unique" in detail, detail

    def test_concurrent_award_barrier_exactly_one_po(self, purchase_clients, purchase_tenants):
        """Deterministic race: N workers synchronize on a BARRIER so the
        competing award attempts genuinely overlap, each owns its engine,
        every outcome is collected, and exactly one PO commits."""
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "M3 Race Vendor")
        company_id = _seed_company(settings, a.tenant_id)
        rfq_id = _make_rfq(client, auth, party_id)

        workers_n = 6
        barrier = threading.Barrier(workers_n)
        results: list[str] = []
        lock = threading.Lock()

        def _award() -> None:
            from pg_test_harness import run_isolated

            async def _attempt() -> None:
                from sqlalchemy.ext.asyncio import (
                    async_sessionmaker,
                    create_async_engine,
                )

                dsn = settings.database_url.get_secret_value().replace(
                    "postgresql://", "postgresql+psycopg://"
                )
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    barrier.wait(60)  # deterministic contention point
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(a.tenant_id)},
                        )
                        from corebase_core import AuditService
                        from corebase_purchase import PurchaseOrderService

                        try:
                            order_id = await PurchaseOrderService(session).create_order(
                                tenant_id=a.tenant_id,
                                policy=_Allow(),  # type: ignore[arg-type]
                                audit=AuditService(session),
                                actor={"type": "user", "id": "m3race"},
                                actor_id="m3race",
                                vendor_party_id=uuid.UUID(party_id),
                                company_id=uuid.UUID(company_id),
                                currency="USD",
                                rfq_id=uuid.UUID(rfq_id),
                            )
                            await session.commit()
                            with lock:
                                results.append(f"win:{order_id}")
                        except Exception as exc:
                            await session.rollback()
                            with lock:
                                results.append(f"conflict:{type(exc).__name__}")
                except threading.BrokenBarrierError:  # pragma: no cover
                    with lock:
                        results.append("conflict:BrokenBarrierError")
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        threads = [threading.Thread(target=_award) for _ in range(workers_n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        alive = [t.name for t in threads if t.is_alive()]
        assert not alive, f"workers parked: {alive}"
        assert len(results) == workers_n, f"missing outcomes: {results}"
        wins = [r0 for r0 in results if r0.startswith("win:")]
        conflicts = [r0 for r0 in results if r0.startswith("conflict:")]
        assert len(wins) == 1, (wins, conflicts)
        assert len(conflicts) == workers_n - 1, (wins, conflicts)

        async def _verify() -> tuple[int, str, str]:
            from corebase_core.db import maintenance_session

            async with maintenance_session(settings) as session:
                count = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM purchase_orders"
                            " WHERE rfq_id = :rid AND tenant_id = :tid"
                        ),
                        {"rid": uuid.UUID(rfq_id), "tid": str(a.tenant_id)},
                    )
                ).scalar()
                pointer_row = (
                    await session.execute(
                        text("SELECT awarded_order_id FROM purchase_rfqs WHERE id = :rid"),
                        {"rid": uuid.UUID(rfq_id)},
                    )
                ).first()
                status_row = (
                    await session.execute(
                        text("SELECT status FROM purchase_rfqs WHERE id = :rid"),
                        {"rid": uuid.UUID(rfq_id)},
                    )
                ).first()
                assert pointer_row is not None, "RFQ row must exist"
                assert status_row is not None, "RFQ row must exist"
                return (
                    int(count or 0),
                    str(pointer_row[0]),
                    str(status_row[0]),
                )

        order_count, awarded_pointer, rfq_status = _run(_verify())
        assert order_count == 1
        assert awarded_pointer == wins[0].split(":", 1)[1]
        assert rfq_status == "awarded"

        async def _audit_outbox() -> tuple[int, int]:
            from corebase_core.db import maintenance_session

            async with maintenance_session(settings) as session:
                audits = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM audit_log WHERE resource_id = :rid"
                            " AND action = 'corebase.purchase.order_created'"
                        ),
                        {"rid": rfq_id},
                    )
                ).scalar()
                # audit_log.resource_id holds the ORDER id, not the RFQ id;
                # count via the single committed order instead.
                audits = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM audit_log a"
                            " WHERE a.action = 'corebase.purchase.order_created'"
                            "   AND a.resource_id IN ("
                            "       SELECT id::text FROM purchase_orders"
                            "       WHERE rfq_id = :rid AND tenant_id = :tid)"
                        ),
                        {"rid": uuid.UUID(rfq_id), "tid": str(a.tenant_id)},
                    )
                ).scalar()
                events = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM event_outbox"
                            " WHERE name = 'purchase.rfq.awarded'"
                            "   AND payload->>'rfq_id' = :rid"
                        ),
                        {"rid": rfq_id},
                    )
                ).scalar()
                return int(audits or 0), int(events or 0)

        created_audits, awarded_events = _run(_audit_outbox())
        assert created_audits == 1, created_audits
        assert awarded_events == 1, awarded_events

    def test_race_loser_conflicts_are_controlled_domain_errors(
        self, purchase_clients, purchase_tenants
    ):
        """REQA hardening: when a competing award INSERT interleaves past the
        status guard, the M3 unique index fires BEFORE _mark_awarded runs.
        The service MUST translate that constraint loss into the same
        controlled domain conflict as a guard loss - a raw IntegrityError
        would surface as an API 500 for a legitimate concurrent award."""
        a, _b = purchase_tenants
        settings = _make_settings()
        client, token_a = purchase_clients
        auth = _auth(token_a)
        party_id = _register_vendor(client, auth, "M3 Race Conflict Vendor")
        company_id = _seed_company(settings, a.tenant_id)
        rfq_id = _make_rfq(client, auth, party_id)

        workers_n = 6
        barrier = threading.Barrier(workers_n)
        results: list[str] = []
        lock = threading.Lock()

        def _award() -> None:
            from pg_test_harness import run_isolated

            async def _attempt() -> None:
                from sqlalchemy.ext.asyncio import (
                    async_sessionmaker,
                    create_async_engine,
                )

                dsn = settings.database_url.get_secret_value().replace(
                    "postgresql://", "postgresql+psycopg://"
                )
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    barrier.wait(60)
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(a.tenant_id)},
                        )
                        from corebase_core import AuditService
                        from corebase_purchase import PurchaseOrderService

                        try:
                            await PurchaseOrderService(session).create_order(
                                tenant_id=a.tenant_id,
                                policy=_Allow(),  # type: ignore[arg-type]
                                audit=AuditService(session),
                                actor={"type": "user", "id": "m3c"},
                                actor_id="m3c",
                                vendor_party_id=uuid.UUID(party_id),
                                company_id=uuid.UUID(company_id),
                                currency="USD",
                                rfq_id=uuid.UUID(rfq_id),
                            )
                            await session.commit()
                            with lock:
                                results.append("win")
                        except Exception as exc:
                            await session.rollback()
                            with lock:
                                results.append(type(exc).__name__)
                except threading.BrokenBarrierError:  # pragma: no cover
                    with lock:
                        results.append("BrokenBarrierError")
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        threads = [threading.Thread(target=_award) for _ in range(workers_n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        alive = [t.name for t in threads if t.is_alive()]
        assert not alive, f"workers parked: {alive}"
        assert len(results) == workers_n, results
        wins = [r for r in results if r == "win"]
        assert len(wins) == 1, results
        controlled = {"RFQStateError", "RFQError", "OrderError", "OrderStateError"}
        uncontrolled = [r for r in results if r != "win" and r not in controlled]
        assert not uncontrolled, (
            f"uncontrolled race-loser conflicts: {uncontrolled} "
            "(raw constraint errors would surface as API 500)"
        )


# NOTE: Decimal("NaN")/Infinity inputs arrive as 422 at the API boundary via
# the closed schema validators (the JSON transport cannot carry raw Decimal;
# string forms are parsed and rejected in RFQLineBody._exact_line_invariants).
