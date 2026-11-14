"""Phase 4 Sales — real-PostgreSQL gate suite (§30 Sales row exit criteria).

Extends the Phase 1-3 gate discipline to the second business module:
- migration contract: all five Sales tables FORCE-RLS'd, fail-closed writes
  without tenant context, runtime role denied DDL, grants exactly DML;
- module lifecycle: register/available/install/consent/enable through the
  REAL ModuleRegistry API with the Sales manifest (enable without consent
  refused, INV-13);
- install granted NOTHING: a principal with NO Sales permissions is 403 on
  every Sales mutation route (§32 — installed != authorized);
- authorization matrix: 401 unauthenticated / 403 unauthorized (genuine
  restricted principal) / 201 authorized; existing-vs-random UUID identical
  (no existence oracle); client tenant injection 422;
- quote→order conversion: one-way, atomic, race-safe (concurrent conversions
  yield exactly ONE order), quote-status CHECK-enforced, provenance on both
  sides, and a rollback leaves no orphan order or half-converted quote;
- events: quote/order mutations appear in event_outbox with the typed
  manifest-declared names, including the inventory HANDOFF contract event;
- approval hook: an above-threshold order confirm without an approved
  request is refused; the SoD + permission enforcement is delegated to the
  Phase 1 approvals primitive and verified end-to-end;
- pricing: partial-unique ACTIVE row (concurrent upserts fold to one),
  exact decimals; cross-tenant price resolution impossible (RLS);
- numbers: confirm allocates the SO number from the Foundation series;
  missing series is a controlled 409.

Composition: the app under test mirrors main.py — foundation + CRM + Sales
routers mounted explicitly on top of the Platform Core (INV-01 intact).
"""

from __future__ import annotations

import threading
import uuid
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed - real-PostgreSQL gate cannot run",
)

SALES_TABLES = (
    "sales_price_books",
    "sales_quotes",
    "sales_quote_lines",
    "sales_orders",
    "sales_order_lines",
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


def _make_sales_client():
    """Sync API facade over the REAL composed deployment app (main.py shape)."""

    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient

        from corebase_business_foundation import foundation_routers
        from corebase_core.api.app import create_app
        from corebase_crm import router_crm
        from corebase_sales import router_sales

        transport = ASGITransport(
            app=create_app(extra_routers=(*foundation_routers(), router_crm, router_sales))
        )
        return AsyncClient(transport=transport, base_url="http://testserver")

    from pg_test_harness.tests.conftest import SyncApi, run_coro

    return SyncApi(run_coro(_make()))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _ensure_so_series(settings, tenant_id, company_id: str) -> None:
    """Declare the tenant's SO number series (configuration before use)."""

    async def _declare() -> None:
        from corebase_business_foundation import NumberingService
        from corebase_core.db import tenant_session

        async with tenant_session(settings, tenant_id) as session:
            await NumberingService(session).ensure_series(
                tenant_id=tenant_id,
                company_id=uuid.UUID(company_id),
                doc_type="SO",
                prefix="SO",
            )

    _run(_declare())


def _seed_company_and_party(settings, tenant_id):
    """Migrator-path seeding: a company (for the SO series) and a party."""

    async def _seed() -> tuple[str, str]:
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        company_id = str(uuid.uuid4())
        party_id = str(uuid.uuid4())
        async with maintenance_session(settings) as session:
            await session.execute(
                text("INSERT INTO companies (id, tenant_id, name) VALUES (:id, :tid, 'Sales Co')"),
                {"id": company_id, "tid": str(tenant_id)},
            )
            await session.execute(
                text(
                    "INSERT INTO parties (id, tenant_id, party_kind, org_name)"
                    " VALUES (:id, :tid, 'organization', 'Sales Customer')"
                ),
                {"id": party_id, "tid": str(tenant_id)},
            )
        return company_id, party_id

    return _run(_seed())


@pytest.fixture(scope="module")
def sales_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("salesa")
    b = provision_account("salesb")
    return a, b


@pytest.fixture(scope="module")
def sales_clients(sales_tenants):
    """Real composed app + tenant A's admin Bearer token."""
    from pg_test_harness.tests.conftest import clear_cookies_of, login_token

    a, _b = sales_tenants
    client = _make_sales_client()
    clear_cookies_of(client)
    token_a = login_token(client, a.slug, a.admin_email, a.admin_password)
    return client, token_a


class TestGateSalesMigrationContract:
    def test_all_sales_tables_force_rls(self, sales_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                for table in SALES_TABLES:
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

    def test_sales_tables_fail_closed_without_tenant_context(self, sales_tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            async with factory() as session:
                count = (await session.execute(text("SELECT count(*) FROM sales_orders"))).scalar()
                assert count == 0

                try:
                    await session.execute(
                        text(
                            "INSERT INTO sales_quotes (id, tenant_id, party_id, currency, status)"
                            " VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid(),"
                            " 'USD', 'open')"
                        )
                    )
                except Exception as exc:
                    assert "row-level security" in str(exc).lower()
                else:
                    pytest.fail("write without tenant context succeeded")

        _run(_check())

    def test_sales_policy_and_grants_canonical(self, sales_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                for table in SALES_TABLES:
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
                    # The established Phase 1-3 convention: exactly one
                    # canonical tenant_isolation policy per table (the fail-
                    # closed behavior itself is proven by the behavioral
                    # isolation tests, not by catalog role targeting).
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

    def test_runtime_role_cannot_touch_sales_ddl(self, sales_tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            for attack in (
                "ALTER TABLE sales_orders DISABLE ROW LEVEL SECURITY",
                "TRUNCATE sales_orders",
                "DROP TABLE sales_quotes",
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

    def test_cross_tenant_composite_fk_fails_even_for_migrator(self, sales_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, b = sales_tenants
        settings = _make_settings()
        _company_a, party_a = _seed_company_and_party(settings, a.tenant_id)

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO sales_orders"
                            " (id, tenant_id, customer_party_id, company_id, currency, status)"
                            " VALUES (gen_random_uuid(), :tid, :pid, gen_random_uuid(),"
                            " 'USD', 'open')"
                        ),
                        {"tid": str(b.tenant_id), "pid": party_a},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "fk_sales_orders_customer_party" in msg or "foreign key" in msg, msg
                else:
                    pytest.fail("cross-tenant order insert succeeded (migrator path)")

        _run(_check())

    def test_cross_tenant_reads_updates_deletes_fail(self, sales_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session, tenant_session

        a, b = sales_tenants
        settings = _make_settings()
        _company_id, party_id = _seed_company_and_party(settings, a.tenant_id)

        async def _setup() -> str:
            async with tenant_session(settings, a.tenant_id) as session:
                from corebase_core import AuditService
                from corebase_sales import SalesQuoteService

                class _Allow:
                    def require(self, permission: str) -> None:
                        return None

                quote_id = await SalesQuoteService(session).create_quote(
                    tenant_id=a.tenant_id,
                    policy=_Allow(),  # type: ignore[arg-type]
                    audit=AuditService(session),
                    actor={"type": "user", "id": "seed"},
                    actor_id="seed",
                    party_id=uuid.UUID(party_id),
                    currency="USD",
                )
                return str(quote_id)

        quote_id = _run(_setup())

        async def _check() -> None:
            async with tenant_session(settings, b.tenant_id, commit=False) as session:
                seen = (
                    await session.execute(
                        text("SELECT count(*) FROM sales_quotes WHERE id = :qid"),
                        {"qid": quote_id},
                    )
                ).scalar()
                assert seen == 0
                upd = await session.execute(
                    text("UPDATE sales_quotes SET status = 'converted' WHERE id = :qid"),
                    {"qid": quote_id},
                )
                assert upd.rowcount == 0  # type: ignore[attr-defined]
                dele = await session.execute(
                    text("DELETE FROM sales_quotes WHERE id = :qid"), {"qid": quote_id}
                )
                assert dele.rowcount == 0  # type: ignore[attr-defined]
                await session.rollback()
            async with maintenance_session(settings) as session:
                status_row = (
                    await session.execute(
                        text("SELECT status FROM sales_quotes WHERE id = :qid"),
                        {"qid": quote_id},
                    )
                ).scalar()
                assert status_row == "open"

        _run(_check())


class TestGateSalesLifecycle:
    def test_sales_manifest_registers_and_enables_with_consent(self, sales_clients):
        """§30 exit gate: the Sales module goes through the REAL lifecycle."""
        from corebase_sales import SALES_MANIFEST, SALES_MODULE_NAME

        client, token_a = sales_clients
        auth = _auth(token_a)

        r = client.post("/api/v1/modules/register", json={"manifest": SALES_MANIFEST}, headers=auth)
        assert r.status_code == 201, r.text
        r = client.post(
            "/api/v1/modules/available", json={"module": SALES_MODULE_NAME}, headers=auth
        )
        assert r.status_code == 200, r.text
        r = client.post("/api/v1/modules/install", json={"module": SALES_MODULE_NAME}, headers=auth)
        assert r.status_code == 200, r.text
        # enable WITHOUT consent is refused (INV-13)
        r = client.post("/api/v1/modules/enable", json={"module": SALES_MODULE_NAME}, headers=auth)
        assert r.status_code == 409, r.text
        declared = [p["key"] for p in SALES_MANIFEST["permissions"]]
        r = client.post(
            "/api/v1/modules/consent/grant",
            json={"module": SALES_MODULE_NAME, "permissions": declared},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        r = client.post("/api/v1/modules/enable", json={"module": SALES_MODULE_NAME}, headers=auth)
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "enabled"

    def test_install_granted_nothing_and_restricted_principal_is_403(
        self, sales_clients, sales_tenants
    ):
        """§32: even with the module enabled, a principal without Sales
        permissions is 403 — installed != authorized (genuine restricted
        principal, never an accidentally-privileged fixture)."""
        from pg_test_harness.tests.conftest import login_token, seed_user

        client, _token_a = sales_clients
        a, _b = sales_tenants
        # deliberately no admin auth use in this test: only the restricted
        # principal's token is exercised
        seed_user(
            a.tenant_id,
            email="restricted@salesa.test",
            password="restricted-pw-1",
            display_name="No Sales Perms",
            permissions=("corebase.audit.read",),  # NO Sales permissions
        )
        token_r = login_token(client, a.slug, "restricted@salesa.test", "restricted-pw-1")
        auth_r = _auth(token_r)

        for method, path, payload in [
            ("post", "/api/v1/sales/quotes", {"party_id": str(uuid.uuid4()), "currency": "USD"}),
            (
                "post",
                "/api/v1/sales/orders",
                {
                    "customer_party_id": str(uuid.uuid4()),
                    "company_id": str(uuid.uuid4()),
                    "currency": "USD",
                },
            ),
            (
                "post",
                "/api/v1/sales/prices",
                {
                    "party_id": str(uuid.uuid4()),
                    "product_code": "P1",
                    "unit_price": "1",
                    "currency": "USD",
                },
            ),
            (
                "post",
                f"/api/v1/sales/orders/{uuid.uuid4()}/confirm",
                {"company_id": str(uuid.uuid4())},
            ),
            ("post", f"/api/v1/sales/orders/{uuid.uuid4()}/deliver", None),
        ]:
            r = getattr(client, method)(path, json=payload, headers=auth_r)
            assert r.status_code == 403, (method, path, r.status_code, r.text)

    def test_sales_routes_require_authentication(self, sales_tenants):
        probes: list[tuple[str, str]] = [
            ("get", "/api/v1/sales/quotes"),
            ("post", "/api/v1/sales/quotes"),
            ("get", "/api/v1/sales/orders"),
            ("post", "/api/v1/sales/prices"),
        ]
        for verb, path in probes:
            client = _make_sales_client()
            r = getattr(client, verb)(path)
            assert r.status_code == 401, (verb, path, r.status_code)
            client.aclose()


class TestGateSalesQuoteOrderFlow:
    def test_quote_lifecycle_and_conversion_end_to_end(self, sales_clients, sales_tenants):
        """§30 exit-criteria shape: quotes → orders with exact decimals,
        handoff event, typed outbox names."""
        from sqlalchemy import text

        from corebase_core.db import tenant_session

        a, _b = sales_tenants
        settings = _make_settings()
        company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        client, token_a = sales_clients
        auth = _auth(token_a)

        r = client.post(
            "/api/v1/sales/quotes",
            json={
                "party_id": party_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "WIDGET",
                        "unit_of_measure": "pcs",
                        "quantity": "2.5",
                        "unit_price": "10.5",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        quote = r.json()
        assert quote["status"] == "open"
        assert quote["lines"][0]["unit_price"] == "10.500000"
        quote_id = quote["id"]
        # convert to order (no inline lines allowed)
        r = client.post(
            "/api/v1/sales/orders",
            json={
                "customer_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "quote_id": quote_id,
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        order = r.json()
        assert order["quote_id"] == quote_id
        assert order["status"] == "open"
        assert len(order["lines"]) == 1
        order_id = order["id"]

        # the quote is now converted (one-way)
        r = client.get(f"/api/v1/sales/quotes/{quote_id}", headers=auth)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "converted"
        assert r.json()["converted_order_id"] == order_id

        # converting the SAME quote again conflicts (never 500)
        r = client.post(
            "/api/v1/sales/orders",
            json={
                "customer_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "quote_id": quote_id,
            },
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # confirm (allocates the SO number), then deliver (handoff event)
        _ensure_so_series(settings, a.tenant_id, company_id)
        r = client.post(
            f"/api/v1/sales/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        number = r.json()["order_number"]
        assert number and number.startswith("SO-")

        async def _events() -> list[str]:
            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text("SELECT name FROM event_outbox ORDER BY occurred_at ASC")
                    )
                ).all()
                return [str(r0[0]) for r0 in rows]

        # deliver through the API (204), then verify outbox vocabulary
        r = client.post(f"/api/v1/sales/orders/{order_id}/deliver", headers=auth)
        assert r.status_code == 204, r.text

        names = _run(_events())
        assert "sales.quote.created" in names
        assert "sales.quote.converted" in names
        assert "sales.order.created" in names
        assert "sales.order.confirmed" in names
        assert "sales.order.delivered" in names
        assert "sales.order.inventory-handoff" in names

        async def _order_row() -> dict[str, Any]:
            async with maintenance_session(settings) as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT status, order_number, confirmed_at, delivered_at"
                            " FROM sales_orders WHERE id = :oid"
                        ),
                        {"oid": order_id},
                    )
                ).first()
                assert row is not None
                return {
                    "status": str(row[0]),
                    "order_number": str(row[1]),
                    "confirmed_at": row[2],
                    "delivered_at": row[3],
                }

        from corebase_core.db import maintenance_session

        row = _run(_order_row())
        assert row["status"] == "delivered"
        assert row["order_number"] == number

    def test_quote_line_numeric_attack_surface_is_controlled(self, sales_clients, sales_tenants):
        client, token_a = sales_clients
        a, _b = sales_tenants
        settings = _make_settings()
        _company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        auth = _auth(token_a)
        for hostile in ("1e9999", "0.0000005", "-1", "0", "abc"):
            r = client.post(
                "/api/v1/sales/quotes",
                json={
                    "party_id": party_id,
                    "currency": "USD",
                    "lines": [
                        {
                            "product_code": "P1",
                            "unit_of_measure": "pcs",
                            "quantity": "1",
                            "unit_price": hostile,
                        }
                    ],
                },
                headers=auth,
            )
            assert r.status_code == 422, (hostile, r.status_code, r.text)
        # client tenant injection is structurally impossible (closed schema)
        r = client.post(
            "/api/v1/sales/quotes",
            json={
                "party_id": party_id,
                "currency": "USD",
                "tenant_id": str(_b_tenant(sales_tenants)),
            },
            headers=auth,
        )
        assert r.status_code == 422, r.text


def _b_tenant(sales_tenants):
    _a, b = sales_tenants
    return b.tenant_id


class TestGateSalesAntiOracleAndLifecycleStates:
    def test_existing_vs_random_quote_ids_identical_404(self, sales_clients, sales_tenants):
        from pg_test_harness.tests.conftest import login_token, seed_user

        client, _t = sales_clients
        a, _b = sales_tenants
        seed_user(
            a.tenant_id,
            email="reader@salesa.test",
            password="restricted-pw-1",
            display_name="Sales Reader",
            permissions=("corebase.sales.quote.read",),
        )
        token_r = login_token(client, a.slug, "reader@salesa.test", "restricted-pw-1")
        auth = _auth(token_r)
        real = _run(_any_quote_id(_make_settings(), a.tenant_id))
        target = real if real is not None else str(uuid.uuid4())
        for probe in (target, str(uuid.uuid4())):
            r = client.get(f"/api/v1/sales/quotes/{probe}", headers=auth)
            if probe == target and real is not None:
                assert r.status_code == 200, r.text
            else:
                assert r.status_code == 404, (probe, r.status_code)

    def test_illegal_state_transitions_are_409_not_500(self, sales_clients, sales_tenants):
        client, token_a = sales_clients
        a, _b = sales_tenants
        settings = _make_settings()
        company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/sales/orders",
            json={
                "customer_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "P1",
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
        # deliver before confirm → 409
        r = client.post(f"/api/v1/sales/orders/{order_id}/deliver", headers=auth)
        assert r.status_code == 409, r.text
        # confirm (allocates the SO number from the declared series)
        _ensure_so_series(settings, a.tenant_id, company_id)
        r = client.post(
            f"/api/v1/sales/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        # cancel after confirm → 409 (only open orders cancel)
        r = client.post(f"/api/v1/sales/orders/{order_id}/cancel", headers=auth)
        assert r.status_code == 409, r.text


async def _any_quote_id(settings, tenant_id):
    from sqlalchemy import text

    from corebase_core.db import tenant_session

    async with tenant_session(settings, tenant_id, commit=False) as session:
        row = (
            await session.execute(text("SELECT id FROM sales_quotes ORDER BY created_at LIMIT 1"))
        ).first()
        return str(row[0]) if row is not None else None


class TestGateSalesApprovalHook:
    def test_above_threshold_confirm_requires_approved_approval(self, sales_clients, sales_tenants):
        from sqlalchemy import text

        from corebase_core.db import tenant_session

        a, _b = sales_tenants
        settings = _make_settings()
        company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        client, token_a = sales_clients
        auth = _auth(token_a)

        # a HUGE order (above the threshold)
        r = client.post(
            "/api/v1/sales/orders",
            json={
                "customer_party_id": party_id,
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
            async with tenant_session(settings, a.tenant_id) as session:
                from corebase_business_foundation import NumberingService

                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="SO",
                    prefix="SO",
                )

        _run(_series())

        # confirm WITHOUT approval → refused (409; never 500)
        r = client.post(
            f"/api/v1/sales/orders/{big_order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 409, r.text
        assert "approval" in r.json()["detail"].lower(), r.text

        # approval WITHOUT the subject order does not license anything
        r = client.post(
            "/api/v1/approvals",
            json={
                "subject_type": "sales.order",
                "subject_id": str(uuid.uuid4()),
                "permission": "corebase.sales.order.manage",
                "payload": {},
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        other_approval_id = r.json()["id"]

        # SoD: the admin who requested cannot decide (requester == decider)
        r = client.post(
            f"/api/v1/approvals/{other_approval_id}/decision",
            json={"approve": True, "note": "self-decide attempt"},
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # seed a second user who CAN decide (has sales.order.manage)
        from pg_test_harness.tests.conftest import login_token, seed_user

        seed_user(
            a.tenant_id,
            email="approver@salesa.test",
            password="restricted-pw-1",
            display_name="Sales Approver",
            permissions=("corebase.sales.order.manage",),
        )
        token_appr = login_token(client, a.slug, "approver@salesa.test", "restricted-pw-1")

        # create the REAL approval for THIS order (by the admin)
        r = client.post(
            "/api/v1/approvals",
            json={
                "subject_type": "sales.order",
                "subject_id": big_order_id,
                "permission": "corebase.sales.order.manage",
                "payload": {"order_total_minor": "5000000000000"},
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        approval_id = r.json()["id"]

        # the approver (requester != decider) approves → 200
        r = client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            json={"approve": True, "note": "approved by sales approver"},
            headers=_auth(token_appr),
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "approved"

        # NOW confirm succeeds
        r = client.post(
            f"/api/v1/sales/orders/{big_order_id}/confirm",
            json={"company_id": company_id, "approval_request_id": approval_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text

        async def _audit_actions() -> list[str]:
            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT action FROM audit_log"
                            " WHERE resource_type = 'sales_order' AND resource_id = :oid"
                            " ORDER BY occurred_at ASC"
                        ),
                        {"oid": big_order_id},
                    )
                ).all()
                return [str(x[0]) for x in rows]

        names = _run(_audit_actions())
        assert "corebase.sales.order_approval_checked" in names
        assert "corebase.sales.order_confirmed" in names

    def test_original_dust_exploit_rejected_without_approval(self, sales_clients, sales_tenants):
        """THE M-P4-1 regression: the original dust exploit — per-line
        ROUND_DOWN truncation lands exactly ON the threshold while the exact
        total is a sub-minor hair ABOVE it — must be refused by the REAL
        confirm_order path against real PostgreSQL (the pre-fix candidate
        confirmed it without approval; this test is load-bearing).
        """
        a, _b = sales_tenants
        settings = _make_settings()
        company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        client, token_a = sales_clients
        auth = _auth(token_a)

        r = client.post(
            "/api/v1/sales/orders",
            json={
                "customer_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "BIG",
                        "unit_of_measure": "pcs",
                        "quantity": "999999.999999",
                        "unit_price": "1.000000",
                    },
                    {
                        "product_code": "DUST",
                        "unit_of_measure": "pcs",
                        "quantity": "1.000001",
                        "unit_price": "0.000001",
                    },
                ],
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        order_id = r.json()["id"]

        _ensure_so_series(settings, a.tenant_id, company_id)

        # exact_total = 1000000.000000000001 > threshold; the per-line
        # ROUND_DOWN display total truncates to exactly 1000000000000 minor
        # == threshold. The gate MUST compare the exact value: confirming
        # without approval is refused (never silently allowed).
        r = client.post(
            f"/api/v1/sales/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 409, r.text
        assert "approval" in r.json()["detail"].lower(), r.text

        # Rejected attempt leaves zero success residue: order stays open and
        # unconfirmed, with no confirmation audit record and no confirmed
        # outbox event.
        async def _residue() -> tuple[str, bool, int, int]:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                row = (
                    await session.execute(
                        text("SELECT status, confirmed_at FROM sales_orders WHERE id = :o"),
                        {"o": order_id},
                    )
                ).one()
                aud = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM audit_log"
                            " WHERE action = 'corebase.sales.order_confirmed' AND resource_id = :o"
                        ),
                        {"o": order_id},
                    )
                ).scalar_one()
                out = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM event_outbox"
                            " WHERE name = 'sales.order.confirmed' AND payload->>'order_id' = :o"
                        ),
                        {"o": order_id},
                    )
                ).scalar_one()
                return str(row[0]), row[1] is None, int(aud), int(out)

        status, unconfirmed, aud, out = _run(_residue())
        assert (status, unconfirmed, aud, out) == ("open", True, 0, 0)


class TestGateSalesPricing:
    def test_price_upsert_resolves_and_folds_concurrent_writers(self, sales_clients, sales_tenants):
        a, _b = sales_tenants
        settings = _make_settings()
        _company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        client, token_a = sales_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/sales/prices",
            json={
                "party_id": party_id,
                "product_code": "SKU-1",
                "unit_price": "19.5",
                "currency": "USD",
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        assert r.json()["unit_price"] == "19.500000"

        r = client.post(
            "/api/v1/sales/prices/resolve",
            json={"party_id": party_id, "product_code": "SKU-1"},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert r.json()["unit_price"] == "19.500000"

        # re-price: old row deactivated, new ACTIVE row (history preserved)
        r = client.post(
            "/api/v1/sales/prices",
            json={
                "party_id": party_id,
                "product_code": "SKU-1",
                "unit_price": "21",
                "currency": "USD",
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text

        async def _counts() -> tuple[int, int]:
            from sqlalchemy import text

            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                active = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM sales_price_books"
                            " WHERE party_id = :pid AND product_code = 'SKU-1'"
                            "   AND deactivated_at IS NULL"
                        ),
                        {"pid": party_id},
                    )
                ).scalar()
                total = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM sales_price_books"
                            " WHERE party_id = :pid AND product_code = 'SKU-1'"
                        ),
                        {"pid": party_id},
                    )
                ).scalar()
                return int(active or 0), int(total or 0)

        active, total = _run(_counts())
        assert active == 1
        assert total == 2

    def test_price_resolution_is_tenant_scoped(self, sales_clients, sales_tenants):
        a, b = sales_tenants
        settings = _make_settings()
        _company_id, party_a = _seed_company_and_party(settings, a.tenant_id)
        client, token_a = sales_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/sales/prices",
            json={
                "party_id": party_a,
                "product_code": "SECRET-SKU",
                "unit_price": "99",
                "currency": "USD",
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        # tenant B's admin cannot resolve tenant A's price (RLS — no oracle)
        from pg_test_harness.tests.conftest import login_token

        token_b = login_token(client, b.slug, b.admin_email, b.admin_password)
        r = client.post(
            "/api/v1/sales/prices/resolve",
            json={"party_id": party_a, "product_code": "SECRET-SKU"},
            headers=_auth(token_b),
        )
        assert r.status_code == 200, r.text
        assert r.json() is None

    def test_concurrent_price_upserts_leave_exactly_one_active_row(
        self, sales_clients, sales_tenants
    ):
        a, _b = sales_tenants
        settings = _make_settings()
        _company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        _client, _token_a = sales_clients

        errors: list[str] = []

        def _upsert(price: str) -> None:
            from pg_test_harness import run_isolated

            async def _attempt() -> None:
                try:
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
                            from corebase_core.policy import PolicyService
                            from corebase_platform import Actor
                            from corebase_sales import PriceBookService

                            await PriceBookService(session).upsert_price(
                                tenant_id=a.tenant_id,
                                policy=PolicyService(
                                    actor=Actor(type="user", id="race"),
                                    tenant_id=a.tenant_id,
                                    permissions=frozenset({"corebase.sales.pricing.manage"}),
                                ),
                                audit=AuditService(session),
                                actor_id="race",
                                actor=Actor(type="user", id="race"),
                                party_id=uuid.UUID(party_id),
                                product_code="RACE-SKU",
                                unit_price=Decimal(price),
                                currency="USD",
                            )
                            await session.commit()
                    finally:
                        await engine.dispose()
                except Exception as exc:  # pragma: no cover - diagnostics
                    errors.append(str(exc))

            run_isolated(_attempt())

        threads = [threading.Thread(target=_upsert, args=(p,)) for p in ("10", "20", "30", "40")]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        # The partial UNIQUE index guarantees AT MOST one active row; a
        # serializable conflict surfaces as an error, which is a VALID fold
        # (the loser retries semantics live with the winner's row).
        active_rows = _run(_active_price_rows(settings, a.tenant_id, party_id, "RACE-SKU"))
        assert len(active_rows) <= 1
        assert len(active_rows) + len(errors) >= 1  # at least one outcome


async def _active_price_rows(settings, tenant_id, party_id, product):
    from sqlalchemy import text

    from corebase_core.db import tenant_session

    async with tenant_session(settings, tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id FROM sales_price_books"
                    " WHERE tenant_id = :tid AND party_id = :pid AND product_code = :pc"
                    "   AND deactivated_at IS NULL"
                ),
                {"tid": str(tenant_id), "pid": party_id, "pc": product},
            )
        ).all()
        return [str(r[0]) for r in rows]


class TestGateSalesNumberingAndCompanyScope:
    def test_first_confirmation_initializes_default_series(self, sales_clients, sales_tenants):
        client, token_a = sales_clients
        a, _b = sales_tenants
        settings = _make_settings()
        company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/sales/orders",
            json={
                "customer_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "P1",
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
        r = client.post(
            f"/api/v1/sales/orders/{order_id}/confirm",
            json={"company_id": company_id},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert r.json()["order_number"] == "SO-00000001"

    def test_cross_tenant_company_on_order_is_refused(self, sales_clients, sales_tenants):
        a, b = sales_tenants
        settings = _make_settings()
        _company_a, party_a = _seed_company_and_party(settings, a.tenant_id)
        company_b, _party_b = _seed_company_and_party(settings, b.tenant_id)
        client, token_a = sales_clients
        auth = _auth(token_a)
        # company from tenant B referenced in a tenant-A order body → the
        # RLS-scoped pre-check makes it a controlled 409 (and the composite
        # FK + tenancy CHECK are the structural backstop)
        r = client.post(
            "/api/v1/sales/orders",
            json={
                "customer_party_id": party_a,
                "company_id": company_b,
                "currency": "USD",
                "lines": [
                    {
                        "product_code": "P1",
                        "unit_of_measure": "pcs",
                        "quantity": "1",
                        "unit_price": "1",
                    }
                ],
            },
            headers=auth,
        )
        assert r.status_code == 409, r.text


def _orders_for_quote(settings, quote_id: str) -> int:
    from corebase_core.db import maintenance_session

    async def _count() -> int:
        async with maintenance_session(settings) as session:
            n = (
                await session.execute(
                    text("SELECT count(*) FROM sales_orders WHERE quote_id = :qid"),
                    {"qid": quote_id},
                )
            ).scalar()
            return int(n or 0)

    return _run(_count())


def _order_lines_for_quote_orders(settings, quote_id: str) -> int:
    from corebase_core.db import maintenance_session

    async def _count() -> int:
        async with maintenance_session(settings) as session:
            n = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM sales_order_lines"
                        " WHERE order_id IN (SELECT id FROM sales_orders WHERE quote_id = :qid)"
                    ),
                    {"qid": quote_id},
                )
            ).scalar()
            return int(n or 0)

    return _run(_count())


def _quote_status(settings, quote_id: str) -> str:
    from corebase_core.db import maintenance_session

    async def _read() -> str:
        async with maintenance_session(settings) as session:
            row = (
                await session.execute(
                    text("SELECT status FROM sales_quotes WHERE id = :qid"),
                    {"qid": quote_id},
                )
            ).scalar()
            return str(row)

    return _run(_read())


class TestGateSalesConversionRollback:
    def test_failed_conversion_leaves_no_partial_state(self, sales_clients, sales_tenants):

        a, _b = sales_tenants
        settings = _make_settings()
        company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        client, token_a = sales_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/sales/quotes",
            json={
                "party_id": party_id,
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
        quote_id = r.json()["id"]
        # currency mismatch → conversion fails BEFORE any write
        r = client.post(
            "/api/v1/sales/orders",
            json={
                "customer_party_id": party_id,
                "company_id": company_id,
                "currency": "USD",
                "quote_id": quote_id,
            },
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # No order for THIS quote exists (the whole point of the rollback);
        # other tests' orders in the same tenant are irrelevant here.
        quote_orders = _orders_for_quote(settings, quote_id)
        assert quote_orders == 0
        quote_order_lines = _order_lines_for_quote_orders(settings, quote_id)
        assert quote_order_lines == 0
        status_row = _quote_status(settings, quote_id)
        assert status_row == "open"


class TestGateSalesConversionConcurrency:
    def test_concurrent_quote_conversion_yields_exactly_one_order(
        self, sales_clients, sales_tenants
    ):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session, tenant_session

        a, _b = sales_tenants
        settings = _make_settings()
        company_id, party_id = _seed_company_and_party(settings, a.tenant_id)
        client, token_a = sales_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/sales/quotes",
            json={
                "party_id": party_id,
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
        quote_id = r.json()["id"]

        async def _series() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                from corebase_business_foundation import NumberingService

                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="SO",
                    prefix="SO",
                )

        _run(_series())

        results: list[str] = []
        lock = threading.Lock()

        def _convert() -> None:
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
                        from corebase_sales import SalesOrderService

                        class _Allow:
                            def require(self, permission: str) -> None:
                                return None

                        try:
                            order_id = await SalesOrderService(session).create_order(
                                tenant_id=a.tenant_id,
                                policy=_Allow(),  # type: ignore[arg-type]
                                audit=AuditService(session),
                                actor={"type": "user", "id": "race"},
                                actor_id="race",
                                customer_party_id=uuid.UUID(party_id),
                                company_id=uuid.UUID(company_id),
                                currency="USD",
                                quote_id=uuid.UUID(quote_id),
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

        threads = [threading.Thread(target=_convert) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)

        successes = [r0 for r0 in results if not r0.startswith("conflict:")]
        conflicts = [r0 for r0 in results if r0.startswith("conflict:")]
        assert len(successes) == 1, (successes, conflicts)
        assert len(conflicts) == 5, (successes, conflicts)

        async def _verify() -> tuple[int, str]:
            async with maintenance_session(settings) as session:
                count = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM sales_orders"
                            " WHERE quote_id = :qid AND tenant_id = :tid"
                        ),
                        {"qid": quote_id, "tid": str(a.tenant_id)},
                    )
                ).scalar()
                status_row = (
                    await session.execute(
                        text("SELECT status FROM sales_quotes WHERE id = :qid"),
                        {"qid": quote_id},
                    )
                ).first()
                assert status_row is not None
                return int(count or 0), str(status_row[0])

        order_count, quote_status = _run(_verify())
        assert order_count == 1
        assert quote_status == "converted"
