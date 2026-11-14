"""Phase 6 Inventory — real-PostgreSQL gate suite (§30 Inventory row exit
criteria: "stock ledger provably consistent (property tests)").

Extends the Phase 1-5 gate discipline to the fourth business module:
- migration contract: all eight Inventory tables FORCE-RLS'd, fail-closed
  writes without tenant context, runtime role denied DDL, canonical grants;
- append-only ledger (INV-18): UPDATE/DELETE denied to the runtime role on
  ``inventory_stock_ledger``; corrections are reversal entries; cross-tenant
  composite FK refuses even the migrator;
- module lifecycle: register/available/install/consent/enable through the
  REAL ModuleRegistry API with the Inventory manifest (enable without
  consent refused, INV-13);
- install granted NOTHING: a principal with NO Inventory permissions is 403
  on every Inventory mutation route (§32);
- exact permission binding per manage route (read-only principal is 403);
- stock flow: warehouse → product → receive → balance → ship → balance;
  overship refused (409, controlled); cancellation writes reversal entries;
  balances are pure SUMs (property-adjacent randomized flow);
- thresholds: low-stock event fires EXACTLY once per level crossing and
  re-arms after restock;
- events: mutations appear in event_outbox with manifest-declared names;
- concurrency: concurrent overship attempts of the same stock yield exactly
  one success (post-CI-#7 harness discipline: worker-owned engines,
  run_isolated, barriers, joined workers, no sleeps-as-proof).

Composition: the app under test mirrors main.py — foundation + CRM + Sales
+ Purchase + Inventory routers mounted explicitly on the Platform Core
(INV-01 intact).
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

INVENTORY_TABLES = (
    "inventory_warehouses",
    "inventory_products",
    "inventory_receipts",
    "inventory_receipt_lines",
    "inventory_shipments",
    "inventory_shipment_lines",
    "inventory_stock_ledger",
    "inventory_transfers",
    "inventory_stock_counts",
    "inventory_reorder_policies",
)

APPEND_ONLY_TABLES = ("inventory_stock_ledger", "integration_webhook_deliveries")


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


def _make_inventory_client():
    """Sync API facade over the REAL composed deployment app (main.py shape)."""

    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient

        from corebase_business_foundation import foundation_routers
        from corebase_core.api.app import create_app
        from corebase_crm import router_crm
        from corebase_inventory import router_inventory
        from corebase_purchase import router_purchase
        from corebase_sales import router_sales

        transport = ASGITransport(
            app=create_app(
                extra_routers=(
                    *foundation_routers(),
                    router_crm,
                    router_sales,
                    router_purchase,
                    router_inventory,
                )
            )
        )
        return AsyncClient(transport=transport, base_url="http://testserver")

    from pg_test_harness.tests.conftest import SyncApi, run_coro

    return SyncApi(run_coro(_make()))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_org(settings, tenant_id) -> tuple[str, str]:
    """Migrator-path seeding: a company + branch (org structure)."""

    async def _seed() -> tuple[str, str]:
        from corebase_core.db import maintenance_session

        company_id = str(uuid.uuid4())
        branch_id = str(uuid.uuid4())
        async with maintenance_session(settings) as session:
            await session.execute(
                text("INSERT INTO companies (id, tenant_id, name) VALUES (:i, :t, 'Inv Co')"),
                {"i": company_id, "t": str(tenant_id)},
            )
            await session.execute(
                text(
                    "INSERT INTO branches (id, tenant_id, company_id, name)"
                    " VALUES (:i, :t, :c, 'HQ Branch')"
                ),
                {"i": branch_id, "t": str(tenant_id), "c": company_id},
            )
        return company_id, branch_id

    return _run(_seed())


def _ensure_series(settings, tenant_id, company_id, doc_type: str, prefix: str) -> None:
    async def _seed() -> None:
        from corebase_business_foundation import NumberingService
        from corebase_core.db import tenant_session

        async with tenant_session(settings, tenant_id) as session:
            await NumberingService(session).ensure_series(
                tenant_id=tenant_id,
                company_id=company_id,
                doc_type=doc_type,
                prefix=prefix,
            )

    _run(_seed())


def _ensure_unit(settings, tenant_id, code: str = "pcs") -> None:
    """Seed the Foundation unit registry with the products' stock-keeping
    unit (products/UoM resolve through the Foundation registry — §30)."""

    async def _seed() -> None:
        from corebase_business_foundation import UnitService
        from corebase_core.db import tenant_session

        async with tenant_session(settings, tenant_id) as session:
            # define_unit is create-or-return-existing (idempotent).
            await UnitService(session).define_unit(
                tenant_id=tenant_id, code=code, dimension="count"
            )
            await session.commit()

    _run(_seed())


def _register_module(client, auth: dict[str, str]) -> None:
    from corebase_inventory import INVENTORY_MANIFEST, INVENTORY_MODULE_NAME

    r = client.post("/api/v1/modules/register", json={"manifest": INVENTORY_MANIFEST}, headers=auth)
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/v1/modules/available", json={"module": INVENTORY_MODULE_NAME}, headers=auth
    )
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/modules/install", json={"module": INVENTORY_MODULE_NAME}, headers=auth)
    assert r.status_code == 200, r.text
    declared = [p["key"] for p in INVENTORY_MANIFEST["permissions"]]
    r = client.post(
        "/api/v1/modules/consent/grant",
        json={"module": INVENTORY_MODULE_NAME, "permissions": declared},
        headers=auth,
    )
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/modules/enable", json={"module": INVENTORY_MODULE_NAME}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "enabled"


class _InventoryWorld:
    """Provisioned tenant + enabled module + catalog fixtures."""

    def __init__(self, client, auth, settings, tenant_id, company_id, branch_id):
        self.client = client
        self.auth = auth
        self.settings = settings
        self.tenant_id = tenant_id
        self.company_id = company_id
        self.branch_id = branch_id

    def warehouse(self, code: str = "WH-1") -> str:
        r = self.client.post(
            "/api/v1/inventory/warehouses",
            json={
                "branch_id": self.branch_id,
                "company_id": self.company_id,
                "code": code,
                "name": "Main Warehouse",
            },
            headers=self.auth,
        )
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    def product(self, code: str = "PROD-1", uom: str = "pcs") -> str:
        r = self.client.post(
            "/api/v1/inventory/products",
            json={"code": code, "name": "Widget", "unit_of_measure": uom},
            headers=self.auth,
        )
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    def receive(self, warehouse_id: str, lines: list[dict[str, str]]) -> dict[str, Any]:
        r = self.client.post(
            "/api/v1/inventory/receipts",
            json={
                "warehouse_id": warehouse_id,
                "company_id": self.company_id,
                "lines": lines,
            },
            headers=self.auth,
        )
        assert r.status_code == 201, r.text
        return dict(r.json())

    def ship(self, warehouse_id: str, lines: list[dict[str, str]]) -> Any:
        return self.client.post(
            "/api/v1/inventory/shipments",
            json={
                "warehouse_id": warehouse_id,
                "company_id": self.company_id,
                "lines": lines,
            },
            headers=self.auth,
        )

    def balance(self, warehouse_id: str, product_id: str) -> str:
        rows = self.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/stock-levels",
            headers=self.auth,
        ).json()
        for row in rows:
            if row["product_id"] == product_id:
                return str(row["balance"])
        return "0"


@pytest.fixture(scope="module")
def inventory_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("inven")
    b = provision_account("inveb")
    return a, b


@pytest.fixture(scope="module")
def inventory_world(inventory_tenants):
    from pg_test_harness.tests.conftest import clear_cookies_of, login_token

    a, _b = inventory_tenants
    settings = _make_settings()
    company_id, branch_id = _seed_org(settings, a.tenant_id)
    client = _make_inventory_client()
    clear_cookies_of(client)
    token_a = login_token(client, a.slug, a.admin_email, a.admin_password)
    auth = _auth(token_a)
    _register_module(client, auth)
    _ensure_unit(settings, a.tenant_id, "pcs")
    _ensure_series(settings, a.tenant_id, company_id, "GRN", "GRN")
    _ensure_series(settings, a.tenant_id, company_id, "SHIP", "SHIP")
    return _InventoryWorld(client, auth, settings, a.tenant_id, company_id, branch_id)


class TestGateInventoryMigrationContract:
    def test_all_inventory_tables_force_rls(self, inventory_tenants):
        from corebase_core.db import maintenance_session

        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                for table in INVENTORY_TABLES:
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

    def test_inventory_tables_fail_closed_without_tenant_context(self, inventory_tenants):
        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            async with factory() as session:
                count = (
                    await session.execute(text("SELECT count(*) FROM inventory_stock_ledger"))
                ).scalar()
                assert count == 0
                try:
                    await session.execute(
                        text(
                            "INSERT INTO inventory_warehouses (id, tenant_id, branch_id,"
                            " company_id, code, name)"
                            " VALUES (gen_random_uuid(), gen_random_uuid(),"
                            " gen_random_uuid(), gen_random_uuid(), 'X', 'X')"
                        )
                    )
                except Exception as exc:
                    assert "row-level security" in str(exc).lower()
                else:
                    pytest.fail("write without tenant context succeeded")

        _run(_check())

    def test_inventory_grants_canonical_and_ledger_is_append_only(self, inventory_tenants):
        from corebase_core.db import maintenance_session

        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                for table in INVENTORY_TABLES:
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
                    names = [str(g[0]) for g in grants]
                    if table in (
                        "inventory_stock_ledger",
                        "inventory_transfers",
                        "inventory_stock_counts",
                    ):
                        assert names == ["INSERT", "SELECT"], (table, names)
                    else:
                        assert names == ["DELETE", "INSERT", "SELECT", "UPDATE"], (table, names)
                    owner = (
                        await session.execute(
                            text("SELECT tableowner FROM pg_tables WHERE tablename = :t"),
                            {"t": table},
                        )
                    ).first()
                    assert owner is not None and str(owner[0]) == "corebase_migrator", table

        _run(_check())

    def test_runtime_role_cannot_update_or_delete_the_ledger(self, inventory_tenants):
        """INV-18 counterfactual: if the append-only grant were ever widened,
        this gate goes RED — the correction path MUST stay reversal-entries."""
        from corebase_core.db import tenant_session

        settings = _make_settings()

        async def _check() -> None:
            for attack in (
                "UPDATE inventory_stock_ledger SET quantity = 0 WHERE false",
                "DELETE FROM inventory_stock_ledger WHERE false",
            ):
                # One transaction per attack: the first denial aborts the
                # transaction — a second attack in the SAME session would
                # report InFailedSqlTransaction instead of the denial itself.
                async with tenant_session(settings, inventory_tenants[0].tenant_id) as session:
                    try:
                        await session.execute(text(attack))
                    except Exception as exc:
                        msg = str(exc).lower()
                        assert "permission denied" in msg, (attack, msg)
                    else:
                        pytest.fail(f"runtime role executed append-only violation: {attack}")

        _run(_check())

    def test_runtime_role_cannot_touch_inventory_ddl(self, inventory_tenants):
        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            for attack in (
                "ALTER TABLE inventory_stock_ledger DISABLE ROW LEVEL SECURITY",
                "TRUNCATE inventory_stock_ledger",
                "DROP TABLE inventory_receipts",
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

    def test_cross_tenant_composite_fk_fails_even_for_migrator(self, inventory_tenants):
        from corebase_core.db import maintenance_session

        _a, b = inventory_tenants
        settings = _make_settings()
        company_id, branch_id = _seed_org(settings, _a.tenant_id)

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO inventory_warehouses (id, tenant_id, branch_id,"
                            " company_id, code, name)"
                            " VALUES (gen_random_uuid(), :tid, :bid, :cid, 'WH-X', 'X')"
                        ),
                        {
                            "tid": str(b.tenant_id),
                            "bid": branch_id,
                            "cid": company_id,
                        },
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "foreign key" in msg or "violates" in msg, msg
                else:
                    pytest.fail(
                        "cross-tenant warehouse branch anchor inserted despite composite FK"
                    )

        _run(_check())

    def test_cross_tenant_reads_updates_fail(self, inventory_world, inventory_tenants):
        from corebase_core.db import tenant_session

        _a, b = inventory_tenants
        settings = _make_settings()
        warehouse_id = inventory_world.warehouse("WH-CROSS")

        async def _cross() -> None:
            async with tenant_session(settings, b.tenant_id) as session:
                count = (
                    await session.execute(
                        text("SELECT count(*) FROM inventory_warehouses WHERE id = :wid"),
                        {"wid": uuid.UUID(warehouse_id)},
                    )
                ).scalar()
                assert count == 0
                result = await session.execute(
                    text("UPDATE inventory_warehouses SET name = 'HACKED' WHERE id = :wid"),
                    {"wid": uuid.UUID(warehouse_id)},
                )
                assert result.rowcount == 0  # type: ignore[attr-defined]

        _run(_cross())

    def test_cross_tenant_semantic_rls_using_side_probes(self, inventory_world, inventory_tenants):
        """§23 semantic USING-side probes: with REAL tenant context (set_config
        — not the fail-closed no-context posture, which is proven
        separately), tenant B must find tenant A's rows INVISIBLE and
        UNWRITABLE across every row-bearing Inventory table — SELECT
        returns nothing, UPDATE and DELETE match zero rows (the policy
        USING clause filters; writes without tenant context are the
        erroring half, proven in test_inventory_tables_fail_closed...).
        The ledger's write-side is additionally grant-denied (proven in
        test_runtime_role_cannot_update_or_delete_the_ledger); here its
        READ side is probed. Tenant A's data is verified intact after
        every probe."""
        from corebase_core.db import tenant_session

        _a, b = inventory_tenants
        settings = _make_settings()
        warehouse_id = inventory_world.warehouse("WH-RLS23")
        product_id = inventory_world.product("PROD-RLS23")
        inventory_world.receive(warehouse_id, [{"product_id": product_id, "quantity": "5"}])
        r = inventory_world.ship(warehouse_id, [{"product_id": product_id, "quantity": "2"}])
        assert r.status_code == 201, r.text
        shipment_id = str(r.json()["id"])
        r = inventory_world.client.put(
            "/api/v1/inventory/reorder-policies",
            json={
                "warehouse_id": warehouse_id,
                "product_id": product_id,
                "reorder_point": "10",
            },
            headers=inventory_world.auth,
        )
        assert r.status_code in (200, 201), r.text

        # Tenant A's row identities (the probe targets).
        targets = {
            "inventory_warehouses": "id",
            "inventory_products": "id",
            "inventory_receipts": "warehouse_id",
            "inventory_receipt_lines": "receipt_id",
            "inventory_shipments": "id",
            "inventory_shipment_lines": "shipment_id",
            "inventory_stock_ledger": "warehouse_id",
            "inventory_reorder_policies": "warehouse_id",
        }
        params: dict[str, Any] = {
            "wid": uuid.UUID(warehouse_id),
            "pid": uuid.UUID(product_id),
            "sid": uuid.UUID(shipment_id),
        }
        id_by_table = {
            "inventory_warehouses": "wid",
            "inventory_products": "pid",
            "inventory_receipts": "wid",
            "inventory_receipt_lines": "wid",
            "inventory_shipments": "sid",
            "inventory_shipment_lines": "sid",
            "inventory_stock_ledger": "wid",
            "inventory_reorder_policies": "wid",
        }

        async def _probes() -> None:
            async with tenant_session(settings, b.tenant_id) as session:
                # READ side: every tenant-A row is INVISIBLE through the
                # policy USING clause (predicate-scoped, so tenant B's own
                # data — if any — would not mask the answer).
                for table, col in targets.items():
                    key = id_by_table[table]
                    count = (
                        await session.execute(
                            text(f"SELECT count(*) FROM {table} WHERE {col} = :{key}"),
                            params,
                        )
                    ).scalar()
                    assert count == 0, table
                # WRITE side: UPDATE and DELETE match ZERO rows on tables
                # where the runtime role holds DML grants — RLS is the
                # only barrier, and it filters (no error, no leak).
                for stmt, pkey in (
                    ("UPDATE inventory_warehouses SET name = 'HACKED' WHERE id = :wid", "wid"),
                    ("UPDATE inventory_products SET name = 'HACKED' WHERE id = :pid", "pid"),
                    (
                        "UPDATE inventory_receipts SET status = 'cancelled'"
                        " WHERE warehouse_id = :wid",
                        "wid",
                    ),
                    (
                        "UPDATE inventory_reorder_policies SET reorder_point = 0"
                        " WHERE warehouse_id = :wid",
                        "wid",
                    ),
                    ("DELETE FROM inventory_products WHERE id = :pid", "pid"),
                    ("DELETE FROM inventory_receipts WHERE warehouse_id = :wid", "wid"),
                    ("DELETE FROM inventory_reorder_policies WHERE warehouse_id = :wid", "wid"),
                ):
                    result = await session.execute(text(stmt), {pkey: params[pkey]})
                    assert result.rowcount == 0, stmt  # type: ignore[attr-defined]

        _run(_probes())

        # Tenant A's data is intact after every probe.
        assert Decimal(inventory_world.balance(warehouse_id, product_id)) == Decimal("3")
        entries = inventory_world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger",
            headers=inventory_world.auth,
        ).json()
        assert [Decimal(e["quantity"]) for e in entries] == [Decimal("5"), Decimal("2")]


class TestGateInventoryLifecycle:
    def test_inventory_manifest_registers_and_enables_with_consent(self, inventory_world):
        # _register_module already ran inside the fixture; assert the final
        # state through the registry API.
        from corebase_inventory import INVENTORY_MODULE_NAME

        client, auth = inventory_world.client, inventory_world.auth
        r = client.post(
            "/api/v1/modules/enable", json={"module": INVENTORY_MODULE_NAME}, headers=auth
        )
        # already enabled → the transition is refused (409) — proving state
        assert r.status_code == 409, r.text

    def test_install_granted_nothing_and_restricted_principal_is_403(
        self, inventory_world, inventory_tenants
    ):
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = inventory_tenants
        client = inventory_world.client

        seed_user(
            a.tenant_id,
            email="restricted@inven.test",
            password="restricted-pw-1",
            display_name="Restricted",
            permissions=(),
        )
        token_r = login_token(client, a.slug, "restricted@inven.test", "restricted-pw-1")
        auth_r = _auth(token_r)

        for method, url, body in (
            (
                "post",
                "/api/v1/inventory/warehouses",
                {
                    "branch_id": str(uuid.uuid4()),
                    "company_id": str(uuid.uuid4()),
                    "code": "X",
                    "name": "X",
                },
            ),
            ("get", "/api/v1/inventory/warehouses", None),
            ("get", "/api/v1/inventory/receipts", None),
            ("get", "/api/v1/inventory/shipments", None),
        ):
            r = getattr(client, method)(url, **({"json": body} if body else {}), headers=auth_r)
            assert r.status_code == 403, (url, r.status_code, r.text)

    def test_exact_permission_is_required_per_manage_route(
        self, inventory_world, inventory_tenants
    ):
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = inventory_tenants
        client = inventory_world.client
        company_id, branch_id = inventory_world.company_id, inventory_world.branch_id

        seed_user(
            a.tenant_id,
            email="readonly@inven.test",
            password="readonly-pw-1",
            display_name="Read Only",
            permissions=(
                "corebase.inventory.warehouse.read",
                "corebase.inventory.catalog.read",
                "corebase.inventory.receipt.read",
                "corebase.inventory.shipment.read",
            ),
        )
        token_r = login_token(client, a.slug, "readonly@inven.test", "readonly-pw-1")
        auth_r = _auth(token_r)

        manage_attacks: tuple[tuple[str, str, dict[str, object]], ...] = (
            (
                "post",
                "/api/v1/inventory/warehouses",
                {"branch_id": branch_id, "company_id": company_id, "code": "RO", "name": "RO"},
            ),
            (
                "post",
                "/api/v1/inventory/products",
                {"code": "RO", "name": "RO", "unit_of_measure": "pcs"},
            ),
            (
                "post",
                "/api/v1/inventory/receipts",
                {
                    "warehouse_id": str(uuid.uuid4()),
                    "company_id": company_id,
                    "lines": [{"product_id": str(uuid.uuid4()), "quantity": "1"}],
                },
            ),
            (
                "post",
                "/api/v1/inventory/shipments",
                {
                    "warehouse_id": str(uuid.uuid4()),
                    "company_id": company_id,
                    "lines": [{"product_id": str(uuid.uuid4()), "quantity": "1"}],
                },
            ),
            (
                "put",
                "/api/v1/inventory/reorder-policies",
                {
                    "warehouse_id": str(uuid.uuid4()),
                    "product_id": str(uuid.uuid4()),
                    "reorder_point": "1",
                },
            ),
        )
        for method, url, body in manage_attacks:
            r = getattr(client, method)(url, json=body, headers=auth_r)
            assert r.status_code == 403, (url, r.status_code, r.text)
        url = f"/api/v1/inventory/reorder-policies/{uuid.uuid4()}/{uuid.uuid4()}"
        assert client.get(url, headers=auth_r).status_code == 403

    def test_inventory_routes_require_authentication(self, inventory_world):
        client = inventory_world.client
        for method, url in (
            ("get", "/api/v1/inventory/warehouses"),
            ("post", "/api/v1/inventory/warehouses"),
            # stock-levels is a warehouse-scoped route (the flat path does
            # not exist — a prior draft of this gate used the wrong URL).
            (
                "get",
                "/api/v1/inventory/warehouses/00000000-0000-0000-0000-000000000000/stock-levels",
            ),
        ):
            r = getattr(client, method)(url, **({"json": {"x": "y"}} if method == "post" else {}))
            assert r.status_code == 401, (url, r.status_code)


class TestGateInventoryStockFlow:
    def test_ledger_filters_one_product_and_keeps_existing_default_order(self, inventory_world):
        world = inventory_world
        warehouse = world.warehouse("WH-ACTIVITY")
        chosen = world.product("PROD-ACTIVITY")
        other = world.product("PROD-OTHER-ACTIVITY")
        world.receive(
            warehouse,
            [
                {"product_id": chosen, "quantity": "5.000001"},
                {"product_id": other, "quantity": "2"},
            ],
        )
        assert world.ship(warehouse, [{"product_id": chosen, "quantity": "1"}]).status_code == 201
        path = f"/api/v1/inventory/warehouses/{warehouse}/ledger"
        old = world.client.get(path, headers=world.auth).json()
        assert len(old) == 3 and old[-1]["entry_kind"] == "shipment"
        params = {"product_id": chosen, "newest_first": "true", "limit": 1}
        first = world.client.get(path, headers=world.auth, params=params).json()
        second = world.client.get(path, headers=world.auth, params={**params, "offset": 1}).json()
        assert first == [old[-1]]
        assert [(row["product_id"], row["quantity"], row["direction"]) for row in second] == [
            (chosen, "5.000001", 1)
        ]
        assert (
            world.client.get(
                path, headers=world.auth, params={"product_id": str(uuid.uuid4())}
            ).json()
            == []
        )

    def test_receive_ship_reversal_round_trip(self, inventory_world):
        """The §30 exit core: the ledger stays provably consistent through a
        full receive → ship → cancel-both round trip (balances are pure
        SUMs; corrections are reversal entries, never edits)."""
        world = inventory_world
        warehouse_id = world.warehouse("WH-FLOW")
        product_id = world.product("PROD-FLOW")

        # receive 100
        receipt = world.receive(warehouse_id, [{"product_id": product_id, "quantity": "100.5"}])
        assert receipt["number"].startswith("GRN")
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("100.5")

        # ship 40.25
        r = world.ship(warehouse_id, [{"product_id": product_id, "quantity": "40.25"}])
        assert r.status_code == 201, r.text
        shipment_id = str(r.json()["id"])
        assert str(r.json()["number"]).startswith("SHIP")
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("60.25")

        # overship refused (controlled 409; balance unchanged)
        r = world.ship(warehouse_id, [{"product_id": product_id, "quantity": "100"}])
        assert r.status_code == 409, r.text
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("60.25")

        # cancel the shipment → reversal restores 100.5
        r = world.client.post(
            f"/api/v1/inventory/shipments/{shipment_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 204, r.text
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("100.5")

        # cancel the receipt → reversal back to 0
        receipt_id = receipt["id"]
        r = world.client.post(
            f"/api/v1/inventory/receipts/{receipt_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 204, r.text
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("0")

        # ledger entries: 4 movements, correct directions, originals untouched
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
        ).json()
        kinds = [e["entry_kind"] for e in entries]
        assert kinds == ["receipt", "shipment", "shipment_reversal", "receipt_reversal"]
        quantities = [Decimal(e["quantity"]) for e in entries]
        assert quantities == [
            Decimal("100.5"),
            Decimal("40.25"),
            Decimal("40.25"),
            Decimal("100.5"),
        ]

        # double-cancel → 409 (one-way lifecycle)
        r = world.client.post(
            f"/api/v1/inventory/receipts/{receipt_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 409, r.text

    def test_receipt_cancellation_reversal_is_availability_guarded(self, inventory_world):
        """CF-05 permanent regression (§21): a receipt cancellation REMOVES
        the received stock (negative reversal entries), so it is
        availability-guarded exactly like a shipment. Ship the received
        stock away first, then cancel: the cancellation is refused with a
        controlled 409, the balance is unchanged, NO partial reversal
        entry is written, and the one-way lifecycle is NOT consumed (the
        refused attempt rolled back wholesale — the same cancellation
        succeeds after restocking the shortfall)."""
        world = inventory_world
        warehouse_id = world.warehouse("WH-CF05")
        product_id = world.product("PROD-CF05")

        receipt = world.receive(warehouse_id, [{"product_id": product_id, "quantity": "10"}])
        r = world.ship(warehouse_id, [{"product_id": product_id, "quantity": "10"}])
        assert r.status_code == 201, r.text
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("0")

        # THE GUARD: cancelling now would drive the balance to -10 — refused.
        receipt_id = receipt["id"]
        r = world.client.post(
            f"/api/v1/inventory/receipts/{receipt_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 409, r.text
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("0")
        kinds = [
            e["entry_kind"]
            for e in world.client.get(
                f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
            ).json()
        ]
        assert kinds == ["receipt", "shipment"]  # no partial reversal

        # Restock exactly the shortfall → the SAME cancellation succeeds
        # (proof the refused attempt did not consume the one-way
        # transition: an already-cancelled receipt would 409 instead).
        world.receive(warehouse_id, [{"product_id": product_id, "quantity": "10"}])
        r = world.client.post(
            f"/api/v1/inventory/receipts/{receipt_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 204, r.text
        # restock 10, then the FIRST receipt's reversal removes its 10.
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("0")
        kinds = [
            e["entry_kind"]
            for e in world.client.get(
                f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
            ).json()
        ]
        assert kinds == ["receipt", "shipment", "receipt", "receipt_reversal"]

    def test_receive_requires_number_series_and_fails_atomically(
        self, inventory_world, inventory_tenants
    ):
        """A tenant WITHOUT a GRN series gets a controlled 409 and ZERO rows
        anywhere (document, lines, ledger) — the rollback proof."""
        from corebase_core.db import maintenance_session

        a, _b = inventory_tenants
        world = inventory_world
        settings = world.settings

        # new company with NO series
        async def _new_company() -> str:
            from corebase_core.db import maintenance_session as ms

            company_id = str(uuid.uuid4())
            async with ms(settings) as session:
                await session.execute(
                    text(
                        "INSERT INTO companies (id, tenant_id, name)"
                        " VALUES (:i, :t, 'No Series Co')"
                    ),
                    {"i": company_id, "t": str(a.tenant_id)},
                )
                await session.execute(
                    text(
                        "INSERT INTO branches (id, tenant_id, company_id, name)"
                        " VALUES (:i, :t, :c, 'Branch B')"
                    ),
                    {"i": str(uuid.uuid4()), "t": str(a.tenant_id), "c": company_id},
                )
            return company_id

        company_id = _run(_new_company())
        # world's warehouse (its own branch/company are consistent), but the
        # RECEIPT names the new company — which has NO GRN series.
        warehouse_id = world.warehouse("WH-NS")
        product_id = world.product("PROD-NS")
        r = world.client.post(
            "/api/v1/inventory/receipts",
            json={
                "warehouse_id": warehouse_id,
                "company_id": company_id,  # no GRN series for this company
                "lines": [{"product_id": product_id, "quantity": "5"}],
            },
            headers=world.auth,
        )
        assert r.status_code == 409, r.text

        async def _verify() -> tuple[int, int, int]:
            async with maintenance_session(settings) as session:
                docs = (
                    await session.execute(
                        text("SELECT count(*) FROM inventory_receipts WHERE company_id = :cid"),
                        {"cid": company_id},
                    )
                ).scalar()
                lines = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM inventory_receipt_lines WHERE product_id = :pid"
                        ),
                        {"pid": uuid.UUID(product_id)},
                    )
                ).scalar()
                ledger = (
                    await session.execute(
                        text("SELECT count(*) FROM inventory_stock_ledger WHERE product_id = :pid"),
                        {"pid": uuid.UUID(product_id)},
                    )
                ).scalar()
                return int(docs or 0), int(lines or 0), int(ledger or 0)

        docs, lines, ledger = _run(_verify())
        assert (docs, lines, ledger) == (0, 0, 0)

    def test_randomized_flow_consistency(self, inventory_world):
        """Property-flavored randomized flow: N random receives/ships against
        two products; the ledger SUM must equal the tracked expected balance
        EXACTLY at every step (the §30 property-test standard, deterministic
        seed)."""
        import random

        world = inventory_world
        rng = random.Random(20260929)
        warehouse_id = world.warehouse("WH-RAND")
        products = [world.product(f"PROD-R{i}") for i in range(2)]
        expected = {p: Decimal("0") for p in products}
        for _step in range(24):
            product = rng.choice(products)
            quantity = Decimal(str(rng.randint(1, 50))) / Decimal(4)  # exact quarters
            if rng.random() < 0.5:
                world.receive(warehouse_id, [{"product_id": product, "quantity": str(quantity)}])
                expected[product] += quantity
            else:
                if expected[product] >= quantity:
                    r = world.ship(
                        warehouse_id, [{"product_id": product, "quantity": str(quantity)}]
                    )
                    assert r.status_code == 201, r.text
                    expected[product] -= quantity
            for p in products:
                assert Decimal(world.balance(warehouse_id, p)) == expected[p]


class TestGateInventoryThresholds:
    def test_low_stock_event_fires_once_per_crossing_and_re_arms(self, inventory_world):
        from sqlalchemy import text as _text

        from corebase_core.db import tenant_session

        world = inventory_world
        warehouse_id = world.warehouse("WH-THRESH")
        product_id = world.product("PROD-THRESH")

        r = world.client.put(
            "/api/v1/inventory/reorder-policies",
            json={
                "warehouse_id": warehouse_id,
                "product_id": product_id,
                "reorder_point": "10",
            },
            headers=world.auth,
        )
        assert r.status_code == 200, r.text

        def low_events() -> int:
            async def _count() -> int:
                async with tenant_session(world.settings, world.tenant_id) as session:
                    rows = (
                        await session.execute(
                            _text(
                                "SELECT id FROM event_outbox"
                                " WHERE name = 'inventory.stock.low'"
                                " AND payload->>'warehouse_id' = :wid"
                                " AND payload->>'product_id' = :pid"
                            ),
                            {"wid": warehouse_id, "pid": product_id},
                        )
                    ).all()
                    return len(rows)

            count: int = _run(_count())
            return count

        # start above the point: receive 50 → no event
        world.receive(warehouse_id, [{"product_id": product_id, "quantity": "50"}])
        assert low_events() == 0

        # cross DOWN: ship 41 → balance 9 ≤ 10 → exactly ONE event
        r = world.ship(warehouse_id, [{"product_id": product_id, "quantity": "41"}])
        assert r.status_code == 201, r.text
        assert low_events() == 1

        # stay below: ship nothing further; another ship below the point does
        # NOT re-fire (9 → 5)
        r = world.ship(warehouse_id, [{"product_id": product_id, "quantity": "4"}])
        assert r.status_code == 201, r.text
        assert low_events() == 1

        # cross UP: cancel the second shipment → balance 9 < 10 still below →
        # no new event; then receive 20 → balance 29 > 10 → flag re-arms
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
        ).json()
        ship_entry = [e for e in entries if e["entry_kind"] == "shipment"][-1]
        r = world.client.post(
            f"/api/v1/inventory/shipments/{ship_entry['source_id']}/cancel",
            json={},
            headers=world.auth,
        )
        assert r.status_code == 204, r.text
        assert low_events() == 1  # still one (balance 9 is below)

        world.receive(warehouse_id, [{"product_id": product_id, "quantity": "20"}])
        assert low_events() == 1  # above point: re-armed, no event fired

        # cross DOWN again → fires again (exactly-once per crossing)
        r = world.ship(warehouse_id, [{"product_id": product_id, "quantity": "25"}])
        assert r.status_code == 201, r.text
        assert low_events() == 2

    def test_reorder_policy_numeric_surface_is_controlled(self, inventory_world):
        world = inventory_world
        warehouse_id = world.warehouse("WH-NUM")
        product_id = world.product("PROD-NUM")
        for hostile in ("NaN", "Infinity", "1e9999", "0.0000005", "100000000000000"):
            r = world.client.put(
                "/api/v1/inventory/reorder-policies",
                json={
                    "warehouse_id": warehouse_id,
                    "product_id": product_id,
                    "reorder_point": hostile,
                },
                headers=world.auth,
            )
            assert r.status_code == 422, (hostile, r.status_code, r.text)

    def test_reorder_policy_lookup_and_removal_after_product_deactivation(
        self, inventory_world, inventory_tenants
    ):
        from pg_test_harness.tests.conftest import login_token

        world = inventory_world
        warehouse_id = world.warehouse("WH-POINT")
        product_id = world.product("PROD-POINT")
        root = "/api/v1/inventory/reorder-policies"
        path = f"{root}/{warehouse_id}/{product_id}"
        result = world.client.get(path, headers=world.auth)
        assert result.status_code == 200 and result.json() is None

        payload = {"warehouse_id": warehouse_id, "product_id": product_id}
        original_id = None
        for point in ("99999999999999.000001", "-0.000001"):
            saved = world.client.put(
                root, json={**payload, "reorder_point": point}, headers=world.auth
            )
            assert saved.status_code == 200, saved.text
            body = saved.json()
            assert body["reorder_point"] == point
            assert original_id is None or body["id"] == original_id
            original_id = body["id"]
            assert world.client.get(path, headers=world.auth).json() == body

        _, other = inventory_tenants
        other_client = _make_inventory_client()
        other_auth = _auth(
            login_token(other_client, other.slug, other.admin_email, other.admin_password)
        )
        _register_module(other_client, other_auth)
        for lookup in (path, f"{root}/{uuid.uuid4()}/{uuid.uuid4()}"):
            result = other_client.get(lookup, headers=other_auth)
            assert result.status_code == 200 and result.json() is None

        result = world.client.post(
            f"/api/v1/inventory/products/{product_id}/deactivate", json={}, headers=world.auth
        )
        assert result.status_code == 204, result.text
        assert world.client.get(path, headers=world.auth).json()["id"] == original_id
        assert world.client.delete(path, headers=world.auth).status_code == 204
        assert world.client.get(path, headers=world.auth).json() is None

    def test_document_quantity_numeric_surface_is_controlled(self, inventory_world):
        world = inventory_world
        warehouse_id = world.warehouse("WH-NUM2")
        product_id = world.product("PROD-NUM2")
        for hostile in ("NaN", "Infinity", "1e9999", "0", "-1", "0.0000005", "100000000000000"):
            r = world.client.post(
                "/api/v1/inventory/receipts",
                json={
                    "warehouse_id": warehouse_id,
                    "company_id": world.company_id,
                    "lines": [{"product_id": product_id, "quantity": hostile}],
                },
                headers=world.auth,
            )
            assert r.status_code == 422, (hostile, r.status_code, r.text)


class TestGateInventoryQuantityServiceBoundary:
    def test_service_rejects_float_and_bool_quantities_before_conversion(self, inventory_world):
        """QA-F-LOW-1 permanent regression, DIRECT-SERVICE level (bypasses
        the API schema entirely — the pydantic boundary is proven in
        test_document_quantity_numeric_surface_is_controlled): a float,
        bool, or int quantity handed straight to StockService.receive/ship
        is rejected BEFORE any str()/Decimal() conversion could launder
        it — 0.1 as a C double must never enter the exact-decimal ledger,
        True must never coerce to Decimal(1), and int must not ride the
        str/Decimal contract. Nothing is written by the hostile calls
        (the guard is the first gate after the permission check), and the
        exact-decimal control path still flows through the SAME calls."""
        from pg_test_harness import run_isolated

        world = inventory_world
        warehouse_id = world.warehouse("WH-SVCQ")
        product_id = world.product("PROD-SVCQ")
        company_id = world.company_id

        hostiles: list[Any] = [0.1, 1.0, True, False, 7]

        async def _scenario() -> None:
            from corebase_contracts import Actor
            from corebase_core import AuditService
            from corebase_core.db import tenant_session
            from corebase_inventory import StockError, StockService

            async def _attempt(lines: list[dict[str, Any]], *, receive: bool) -> None:
                async with tenant_session(world.settings, world.tenant_id) as session:
                    kwargs: dict[str, Any] = dict(
                        tenant_id=world.tenant_id,
                        policy=_Allow(),  # type: ignore[arg-type]
                        audit=AuditService(session),
                        actor=Actor(type="user", id="qa-low1"),
                        actor_id="qa-low1",
                        warehouse_id=uuid.UUID(warehouse_id),
                        company_id=uuid.UUID(company_id),
                        lines=lines,
                    )
                    service = StockService(session)
                    if receive:
                        await service.receive(**kwargs)
                    else:
                        await service.ship(**kwargs)

            for hostile in hostiles:
                lines = [{"product_id": uuid.UUID(product_id), "quantity": hostile}]
                for receive in (True, False):
                    with pytest.raises(StockError):
                        await _attempt(lines, receive=receive)

            # CONTROL: the exact-decimal primitive still flows through the
            # same direct-service calls (string and Decimal spellings).
            await _attempt([{"product_id": uuid.UUID(product_id), "quantity": "3"}], receive=True)
            await _attempt(
                [{"product_id": uuid.UUID(product_id), "quantity": Decimal("1.5")}],
                receive=False,
            )

        run_isolated(_scenario())

        # The hostile attempts wrote NOTHING (the guard precedes every
        # write); the control receive of 3 minus the control ship of 1.5
        # leaves exactly 1.5 — pure ledger arithmetic, no drift.
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("1.5")


class TestGateInventoryEvents:
    def test_mutations_appear_in_outbox_with_manifest_names(self, inventory_world):
        from sqlalchemy import text as _text

        from corebase_core.db import tenant_session

        world = inventory_world
        warehouse_id = world.warehouse("WH-EVT")
        product_id = world.product("PROD-EVT")
        world.receive(warehouse_id, [{"product_id": product_id, "quantity": "3"}])

        async def _names() -> list[str]:
            async with tenant_session(world.settings, world.tenant_id) as session:
                rows = (
                    await session.execute(
                        _text(
                            "SELECT name FROM event_outbox WHERE name LIKE 'inventory.%'"
                            " ORDER BY occurred_at ASC"
                        )
                    )
                ).all()
                return [str(x[0]) for x in rows]

        names = _run(_names())
        assert "inventory.receipt.received" in names


class TestGateInventoryConcurrency:
    def test_concurrent_overship_yields_exactly_one_success(self, inventory_world):
        """Post-CI-#7 discipline: worker-owned engines, run_isolated,
        barrier start, explicit outcomes, joined workers. Six concurrent
        ships of 60 against a balance of 100 → exactly ONE success, five
        controlled conflicts, ledger exactly consistent."""
        world = inventory_world
        warehouse_id = world.warehouse("WH-RACE")
        product_id = world.product("PROD-RACE")
        world.receive(warehouse_id, [{"product_id": product_id, "quantity": "100"}])

        results: list[str] = []
        lock = threading.Lock()
        start = threading.Barrier(6)

        def _ship() -> None:
            from pg_test_harness import run_isolated

            async def _attempt() -> None:
                from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

                dsn = world.settings.database_url.get_secret_value().replace(
                    "postgresql://", "postgresql+psycopg://"
                )
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    start.wait()  # barrier start (synchronous; threading.Barrier)
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(world.tenant_id)},
                        )
                        from corebase_contracts import Actor
                        from corebase_core import AuditService
                        from corebase_inventory import StockService

                        try:
                            await StockService(session).ship(
                                tenant_id=world.tenant_id,
                                policy=_Allow(),  # type: ignore[arg-type]
                                audit=AuditService(session),
                                actor=Actor(type="user", id="race"),
                                actor_id="race",
                                warehouse_id=uuid.UUID(warehouse_id),
                                company_id=uuid.UUID(world.company_id),
                                lines=[
                                    {
                                        "product_id": uuid.UUID(product_id),
                                        "quantity": Decimal("60"),
                                    }
                                ],
                            )
                            await session.commit()
                            with lock:
                                results.append("ok")
                        except Exception as exc:
                            await session.rollback()
                            with lock:
                                results.append(f"conflict:{type(exc).__name__}")
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        threads = [threading.Thread(target=_ship) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)

        alive = [t.name for t in threads if t.is_alive()]
        assert not alive, f"workers still alive after join window: {alive}"
        successes = [r0 for r0 in results if r0 == "ok"]
        conflicts = [r0 for r0 in results if r0.startswith("conflict:")]
        assert len(successes) == 1, (successes, conflicts)
        assert len(conflicts) == 5, (successes, conflicts)

        # ledger consistency: exactly one 60-shipment entry; balance 40
        assert Decimal(world.balance(warehouse_id, product_id)) == Decimal("40")
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
        ).json()
        ship_entries = [e for e in entries if e["entry_kind"] == "shipment"]
        assert len(ship_entries) == 1
        assert Decimal(ship_entries[0]["quantity"]) == Decimal("60")


class TestGateInventoryLedgerIdentity:
    """REQA-F-1 permanent regressions — the stock-ledger duplicate identity.

    A ledger ROW is ONE (producing act, product movement): the duplicate
    identity is (source_type, source_id, entry_kind, product_id) at the
    service pre-check, the ORM metadata, and the migration-0010 partial
    UNIQUE index alike. The pre-fix act-only identity collapsed a
    multi-product document's distinct product movements into one false
    "duplicate" key — the second line of every multi-product receive/ship
    raised StockLedgerError and the ADR-0005 atomic rollback erased the
    whole document.
    """

    def test_multi_product_receive_persists_lines_ledger_balances_audit_outbox(
        self, inventory_world
    ) -> None:
        """REQA-F-1 direct catcher (§8/§13): ONE receipt with product A x 5
        AND product B x 7 SUCCEEDS — both document lines persist, both
        product movements land in the ledger under the same source, balances
        are exact, and audit/outbox behavior is unchanged. Pre-fix this
        raised StockLedgerError on B's append and rolled back everything."""
        from sqlalchemy import text as _text

        from corebase_core.db import tenant_session

        world = inventory_world
        warehouse_id = world.warehouse("WH-MP1")
        product_a = world.product("PROD-MP1-A")
        product_b = world.product("PROD-MP1-B")

        # THE REGRESSION: a multi-product receive through the REAL API path.
        receipt = world.receive(
            warehouse_id,
            [
                {"product_id": product_a, "quantity": "5"},
                {"product_id": product_b, "quantity": "7"},
            ],
        )
        receipt_id = receipt["id"]

        # Both document lines persisted (keyed by product for assertion).
        detail = world.client.get(
            f"/api/v1/inventory/receipts/{receipt_id}", headers=world.auth
        ).json()
        lines_by_product = {ln["product_id"]: ln for ln in detail["lines"]}
        assert set(lines_by_product) == {product_a, product_b}
        assert Decimal(lines_by_product[product_a]["quantity"]) == Decimal("5")
        assert Decimal(lines_by_product[product_b]["quantity"]) == Decimal("7")

        # Both ledger movements exist under the SAME source act identity.
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
        ).json()
        receipt_entries = [e for e in entries if e["entry_kind"] == "receipt"]
        assert len(receipt_entries) == 2
        assert {e["source_id"] for e in receipt_entries} == {receipt_id}
        by_product = {e["product_id"]: e for e in receipt_entries}
        assert set(by_product) == {product_a, product_b}
        assert Decimal(by_product[product_a]["quantity"]) == Decimal("5")
        assert Decimal(by_product[product_b]["quantity"]) == Decimal("7")
        assert all(int(e["direction"]) == 1 for e in receipt_entries)

        # Exact balances (§15) — not just "no exception".
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("5")
        assert Decimal(world.balance(warehouse_id, product_b)) == Decimal("7")

        # Audit + outbox behavior unchanged (one act, one event).
        settings = world.settings

        async def _trails() -> tuple[list[str], list[str]]:
            async with tenant_session(settings, world.tenant_id) as session:
                audit_rows = (
                    await session.execute(
                        _text(
                            "SELECT action FROM audit_log"
                            " WHERE action LIKE 'corebase.inventory.%'"
                            " ORDER BY occurred_at ASC"
                        )
                    )
                ).all()
                outbox_rows = (
                    await session.execute(
                        _text(
                            "SELECT name FROM event_outbox"
                            " WHERE name LIKE 'inventory.%'"
                            " ORDER BY occurred_at ASC"
                        )
                    )
                ).all()
                return [str(r[0]) for r in audit_rows], [str(r[0]) for r in outbox_rows]

        audit_actions, outbox_names = _run(_trails())
        assert "corebase.inventory.receipt_received" in audit_actions
        assert "inventory.receipt.received" in outbox_names

    def test_multi_product_lifecycle_receive_ship_cancel_exact_balances(
        self, inventory_world
    ) -> None:
        """REQA-F-1 round trip (§9/§14/§15): multi-product RECEIVE →
        multi-product SHIP → supported multi-product CANCEL of both
        documents, verifying documents, lines, ledger, balances, lifecycle
        state, audit, and outbox after each step. A reversal under the SAME
        source as its original never collides (entry_kind differs), and a
        duplicate reversal cannot apply twice (one-way lifecycle + ledger
        identity). Final state is mathematically exact: 0."""
        world = inventory_world
        warehouse_id = world.warehouse("WH-MP2")
        product_a = world.product("PROD-MP2-A")
        product_b = world.product("PROD-MP2-B")

        def _movements() -> dict[str, dict[str, tuple[Decimal, int]]]:
            # Product-keyed: UUID order must never influence the assertions.
            entries = world.client.get(
                f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
            ).json()
            grouped: dict[str, dict[str, tuple[Decimal, int]]] = {}
            for e in entries:
                grouped.setdefault(str(e["entry_kind"]), {})[str(e["product_id"])] = (
                    Decimal(str(e["quantity"])),
                    int(e["direction"]),
                )
            return grouped

        # 1) multi-product RECEIVE: A x 5, B x 7
        receipt = world.receive(
            warehouse_id,
            [
                {"product_id": product_a, "quantity": "5"},
                {"product_id": product_b, "quantity": "7"},
            ],
        )
        receipt_id = receipt["id"]
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("5")
        assert Decimal(world.balance(warehouse_id, product_b)) == Decimal("7")
        detail = world.client.get(
            f"/api/v1/inventory/receipts/{receipt_id}", headers=world.auth
        ).json()
        assert detail["status"] == "received"
        assert len(detail["lines"]) == 2
        movements = _movements()
        assert movements["receipt"] == {
            product_a: (Decimal("5"), 1),
            product_b: (Decimal("7"), 1),
        }

        # 2) multi-product SHIP: A x 2, B x 3
        r = world.ship(
            warehouse_id,
            [
                {"product_id": product_a, "quantity": "2"},
                {"product_id": product_b, "quantity": "3"},
            ],
        )
        assert r.status_code == 201, r.text
        shipment_id = str(r.json()["id"])
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("3")
        assert Decimal(world.balance(warehouse_id, product_b)) == Decimal("4")
        shipment = world.client.get(
            f"/api/v1/inventory/shipments/{shipment_id}", headers=world.auth
        ).json()
        assert shipment["status"] == "shipped"
        assert len(shipment["lines"]) == 2
        movements = _movements()
        assert movements["shipment"] == {
            product_a: (Decimal("2"), -1),
            product_b: (Decimal("3"), -1),
        }

        # 3) multi-product CANCEL of the shipment: reversal restores stock.
        r = world.client.post(
            f"/api/v1/inventory/shipments/{shipment_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 204, r.text
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("5")
        assert Decimal(world.balance(warehouse_id, product_b)) == Decimal("7")
        shipment = world.client.get(
            f"/api/v1/inventory/shipments/{shipment_id}", headers=world.auth
        ).json()
        assert shipment["status"] == "cancelled"
        movements = _movements()
        # Reversals live under the SAME source as the original (distinct
        # entry_kind — no original/reversal identity collision).
        assert movements["shipment_reversal"] == {
            product_a: (Decimal("2"), 1),
            product_b: (Decimal("3"), 1),
        }

        # 4) duplicate reversal CANNOT apply twice (one-way lifecycle;
        #    no extra ledger entries either way).
        r = world.client.post(
            f"/api/v1/inventory/shipments/{shipment_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 409, r.text
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("5")
        assert _movements()["shipment_reversal"] == {
            product_a: (Decimal("2"), 1),
            product_b: (Decimal("3"), 1),
        }

        # 5) multi-product CANCEL of the receipt: back to zero, exactly.
        r = world.client.post(
            f"/api/v1/inventory/receipts/{receipt_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 204, r.text
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("0")
        assert Decimal(world.balance(warehouse_id, product_b)) == Decimal("0")
        detail = world.client.get(
            f"/api/v1/inventory/receipts/{receipt_id}", headers=world.auth
        ).json()
        assert detail["status"] == "cancelled"
        movements = _movements()
        assert movements["receipt_reversal"] == {
            product_a: (Decimal("5"), -1),
            product_b: (Decimal("7"), -1),
        }

        # 6) duplicate receipt reversal CANNOT apply twice.
        r = world.client.post(
            f"/api/v1/inventory/receipts/{receipt_id}/cancel", json={}, headers=world.auth
        )
        assert r.status_code == 409, r.text
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("0")
        assert Decimal(world.balance(warehouse_id, product_b)) == Decimal("0")
        movements = _movements()
        assert len(movements["receipt_reversal"]) == 2

        # Full movement census for this warehouse: 2 receipts, 2 shipments,
        # 2 shipment reversals, 2 receipt reversals — nothing extra.
        assert {k: len(v) for k, v in movements.items()} == {
            "receipt": 2,
            "shipment": 2,
            "shipment_reversal": 2,
            "receipt_reversal": 2,
        }

        # 7) audit + outbox describe exactly the four committed acts.
        from sqlalchemy import text as _text

        from corebase_core.db import tenant_session

        async def _trails() -> tuple[list[str], list[str]]:
            async with tenant_session(world.settings, world.tenant_id) as session:
                audit_rows = (
                    await session.execute(
                        _text(
                            "SELECT action FROM audit_log"
                            " WHERE action LIKE 'corebase.inventory.%'"
                            " ORDER BY occurred_at ASC"
                        )
                    )
                ).all()
                outbox_rows = (
                    await session.execute(
                        _text(
                            "SELECT name FROM event_outbox"
                            " WHERE name LIKE 'inventory.%'"
                            " ORDER BY occurred_at ASC"
                        )
                    )
                ).all()
                return [str(r[0]) for r in audit_rows], [str(r[0]) for r in outbox_rows]

        audit_actions, outbox_names = _run(_trails())
        for action in (
            "corebase.inventory.receipt_received",
            "corebase.inventory.shipment_shipped",
            "corebase.inventory.shipment_cancelled",
            "corebase.inventory.receipt_cancelled",
        ):
            assert action in audit_actions
        for name in (
            "inventory.receipt.received",
            "inventory.shipment.shipped",
            "inventory.shipment.cancelled",
            "inventory.receipt.cancelled",
        ):
            assert name in outbox_names

    def test_same_product_repeated_line_rejected_at_boundary(self, inventory_world) -> None:
        """§10 adversarial case resolved from repository truth: one document
        with the SAME product on two lines is NOT legitimate —
        StockService._check_lines rejects it deliberately ("one ledger
        movement per product — the balance guard and reversal arithmetic
        stay line-exact"), which is precisely what makes
        (source, kind, product) a complete movement identity. The rejection
        is a controlled 409 at the API boundary and writes NOTHING. A
        single-line document on the same data still succeeds (the boundary
        is precise, not a broken endpoint)."""
        world = inventory_world
        warehouse_id = world.warehouse("WH-DUPLINE")
        product_a = world.product("PROD-DUPLINE-A")

        r = world.client.post(
            "/api/v1/inventory/receipts",
            json={
                "warehouse_id": warehouse_id,
                "company_id": world.company_id,
                "lines": [
                    {"product_id": product_a, "quantity": "5"},
                    {"product_id": product_a, "quantity": "3"},
                ],
            },
            headers=world.auth,
        )
        assert r.status_code == 409, r.text
        assert "duplicate product" in r.text

        # Nothing was written by the refused document (atomic boundary).
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("0")
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
        ).json()
        assert entries == []

        # CONTROL: the same data accepts a single-line document.
        receipt = world.receive(warehouse_id, [{"product_id": product_a, "quantity": "8"}])
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("8")
        detail = world.client.get(
            f"/api/v1/inventory/receipts/{receipt['id']}", headers=world.auth
        ).json()
        assert len(detail["lines"]) == 1

    def test_exact_retry_idempotent_and_sibling_product_line_not_a_duplicate(
        self, inventory_world
    ) -> None:
        """§11 + §13 at the ledger-identity layer (the layer where the
        invariant is defined): re-appending the SAME logical movement
        (same source, same entry_kind, same product) raises the controlled
        StockLedgerError and mutates nothing — while a SIBLING product line
        under the SAME source act is accepted (the REQA-F-1 catcher: the
        pre-fix act-only identity would refuse it as a false duplicate).
        Public API paths cannot re-emit one act's identity (document ids are
        server-generated uuid4), so the idempotency backstop is exercised
        through the service's own append path — the same path every
        receive/ship/cancel act uses."""
        from corebase_core.db import tenant_session
        from corebase_inventory import StockLedgerError, StockService

        world = inventory_world
        warehouse_id = world.warehouse("WH-RETRY")
        product_a = world.product("PROD-RETRY-A")
        product_b = world.product("PROD-RETRY-B")

        # A REAL receive through the API commits movement (receipt, R, 'receipt', A).
        receipt = world.receive(warehouse_id, [{"product_id": product_a, "quantity": "5"}])
        receipt_id = uuid.UUID(receipt["id"])
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("5")

        async def _reappend_same_movement() -> None:
            async with tenant_session(world.settings, world.tenant_id) as session:
                await StockService(session)._append_ledger(
                    tenant_id=world.tenant_id,
                    warehouse_id=uuid.UUID(warehouse_id),
                    product_id=product_a,
                    direction=1,
                    quantity=Decimal("5"),
                    entry_kind="receipt",
                    source_type="inventory.receipt",
                    source_id=receipt_id,
                    receipt_id=receipt_id,
                    shipment_id=None,
                )

        with pytest.raises(StockLedgerError):
            _run(_reappend_same_movement())

        # The refused retry mutated NOTHING: one movement, one balance.
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("5")
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
        ).json()
        assert len([e for e in entries if e["source_id"] == str(receipt_id)]) == 1

        # SIBLING product line under the SAME source act: NOT a duplicate
        # (the corrected identity distinguishes product movements).
        async def _append_sibling() -> None:
            async with tenant_session(world.settings, world.tenant_id) as session:
                await StockService(session)._append_ledger(
                    tenant_id=world.tenant_id,
                    warehouse_id=uuid.UUID(warehouse_id),
                    product_id=product_b,
                    direction=1,
                    quantity=Decimal("7"),
                    entry_kind="receipt",
                    source_type="inventory.receipt",
                    source_id=receipt_id,
                    receipt_id=receipt_id,
                    shipment_id=None,
                )

        _run(_append_sibling())
        assert Decimal(world.balance(warehouse_id, product_b)) == Decimal("7")
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
        ).json()
        sibling = [e for e in entries if e["source_id"] == str(receipt_id)]
        assert len(sibling) == 2
        assert {e["product_id"] for e in sibling} == {product_a, product_b}

    def test_concurrent_duplicate_movement_yields_exactly_one_effect(self, inventory_world) -> None:
        """§12: two workers attempt the SAME logical ledger movement
        concurrently on REAL PostgreSQL (post-CI-#7 discipline: worker-owned
        engines, run_isolated, event synchronization, joined workers, no
        sleeps-as-proof). Exactly ONE movement commits; the loser is the
        controlled StockLedgerError (rejected by the pre-check or the
        partial-UNIQUE index backstop, depending on interleaving — both are
        components of the designed two-layer guard), never a raw integrity
        leak; the balance is mutated exactly once."""
        from corebase_inventory import StockLedgerError, StockService

        world = inventory_world
        warehouse_id = world.warehouse("WH-DUPRACE")
        product_a = world.product("PROD-DUPRACE-A")
        product_b = world.product("PROD-DUPRACE-B")

        # Baseline: a REAL receive commits A's movement through the API.
        world.receive(warehouse_id, [{"product_id": product_a, "quantity": "5"}])

        # The raced movement identity: B's receipt movement (fresh source id
        # per attempt — exactly the multi-product-under-one-act shape).
        raced_source = uuid.uuid4()

        results: list[str] = []
        lock = threading.Lock()
        inserted = threading.Event()

        async def _append(session: Any) -> None:
            await StockService(session)._append_ledger(
                tenant_id=world.tenant_id,
                warehouse_id=uuid.UUID(warehouse_id),
                product_id=product_b,
                direction=1,
                quantity=Decimal("3"),
                entry_kind="receipt",
                source_type="inventory.receipt",
                source_id=raced_source,
                receipt_id=None,
                shipment_id=None,
            )

        def _worker(role: str) -> None:
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

            from pg_test_harness import run_isolated

            async def _pass() -> None:
                dsn = world.settings.database_url.get_secret_value().replace(
                    "postgresql://", "postgresql+psycopg://"
                )
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(world.tenant_id)},
                        )
                        if role == "first":
                            await _append(session)  # uncommitted INSERT
                            inserted.set()
                            await session.commit()
                            with lock:
                                results.append("ok")
                        else:
                            assert inserted.wait(30), "first worker never inserted"
                            try:
                                await _append(session)
                                await session.commit()
                                with lock:
                                    results.append("ok")
                            except StockLedgerError as exc:
                                await session.rollback()
                                with lock:
                                    results.append(f"conflict:{type(exc).__name__}")
                finally:
                    await engine.dispose()

            run_isolated(_pass())

        t1 = threading.Thread(target=_worker, args=("first",), name="duprace-first")
        t2 = threading.Thread(target=_worker, args=("second",), name="duprace-second")
        t1.start()
        t2.start()
        t1.join(120)
        t2.join(120)
        alive = [t.name for t in (t1, t2) if t.is_alive()]
        assert not alive, f"workers still alive after join window: {alive}"

        # Exactly one authoritative effect; the loser is the CONTROLLED
        # domain error (never a raw IntegrityError/500 leak).
        assert sorted(results) == ["conflict:StockLedgerError", "ok"], results

        # Exactly ONE ledger movement for the raced identity; balances
        # mutated exactly once (A from the real receive, B from the winner).
        assert Decimal(world.balance(warehouse_id, product_a)) == Decimal("5")
        assert Decimal(world.balance(warehouse_id, product_b)) == Decimal("3")
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse_id}/ledger", headers=world.auth
        ).json()
        raced = [e for e in entries if e["source_id"] == str(raced_source)]
        assert len(raced) == 1, raced
        assert raced[0]["product_id"] == product_b
        assert Decimal(raced[0]["quantity"]) == Decimal("3")

    def test_ledger_uniqueness_backstop_is_structural(
        self, inventory_world, inventory_tenants
    ) -> None:
        """§16/§17/§18: the DATABASE itself enforces the corrected invariant,
        independent of all service code. (1) The partial UNIQUE index at
        head is exactly (source_type, source_id, entry_kind, product_id)
        WHERE source_id IS NOT NULL — ORM metadata and migration DDL agree.
        (2) Direct SQL: two DISTINCT product movements under ONE source are
        ACCEPTED; the same product under a DIFFERENT source is ACCEPTED; an
        exact duplicate of one movement is REJECTED with a unique violation.
        (3) Cross-tenant substitution stays structurally blocked: a ledger
        row naming another tenant's receipt/warehouse/product under this
        tenant's id is refused by the composite foreign keys."""
        from corebase_core import is_unique_violation
        from corebase_core.db import maintenance_session

        a, b = inventory_tenants
        world = inventory_world
        settings = world.settings
        warehouse_id = world.warehouse("WH-DBPROOF")
        product_a = world.product("PROD-DBPROOF-A")
        product_b = world.product("PROD-DBPROOF-B")
        # A real receipt (tenant A) for the FK substitution probe.
        receipt_id = world.receive(warehouse_id, [{"product_id": product_a, "quantity": "1"}])["id"]

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                # (1a) Exact index columns, in order.
                cols = (
                    await session.execute(
                        text(
                            "SELECT a.attname"
                            " FROM pg_index i"
                            " JOIN pg_class c ON c.oid = i.indexrelid"
                            " JOIN pg_class t ON t.oid = i.indrelid"
                            " CROSS JOIN LATERAL unnest(i.indkey::smallint[])"
                            " WITH ORDINALITY AS k(attnum, ord)"
                            " JOIN pg_attribute a ON a.attrelid = i.indrelid"
                            " AND a.attnum = k.attnum"
                            " WHERE c.relname = 'uq_inventory_stock_ledger_source'"
                            " AND t.relname = 'inventory_stock_ledger'"
                            " ORDER BY k.ord"
                        )
                    )
                ).all()
                assert [str(r[0]) for r in cols] == [
                    "source_type",
                    "source_id",
                    "entry_kind",
                    "product_id",
                ], cols

                # (1b) UNIQUE + partial predicate.
                meta = (
                    await session.execute(
                        text(
                            "SELECT i.indisunique, pg_get_expr(i.indpred, i.indrelid)"
                            " FROM pg_index i"
                            " JOIN pg_class c ON c.oid = i.indexrelid"
                            " WHERE c.relname = 'uq_inventory_stock_ledger_source'"
                        )
                    )
                ).first()
                assert meta is not None
                assert bool(meta[0]) and str(meta[1]) == "(source_id IS NOT NULL)", meta

        _run(_check())

        source_id = uuid.uuid4()

        def _ledger_insert(product: uuid.UUID, source: uuid.UUID) -> None:
            async def _ins() -> None:
                async with maintenance_session(settings) as session:
                    await session.execute(
                        text(
                            "INSERT INTO inventory_stock_ledger"
                            " (id, tenant_id, warehouse_id, product_id, direction,"
                            " quantity, entry_kind, source_type, source_id,"
                            " receipt_id, shipment_id)"
                            " VALUES (gen_random_uuid(), :tid, :wid, :pid, 1, :qty,"
                            " 'receipt', 'inventory.receipt', :sid, NULL, NULL)"
                        ),
                        {
                            "tid": str(a.tenant_id),
                            "wid": warehouse_id,
                            "pid": str(product),
                            "qty": "2.5",
                            "sid": str(source),
                        },
                    )

            _run(_ins())

        # (2a) Two DISTINCT legitimate product movements under ONE source:
        # both accepted by the database itself (the REQA-F-1 invariant).
        _ledger_insert(uuid.UUID(product_a), source_id)
        _ledger_insert(uuid.UUID(product_b), source_id)

        # (2b) The same product under a DIFFERENT source: accepted (the
        # identity is per-movement, not product-global).
        other_source = uuid.uuid4()
        _ledger_insert(uuid.UUID(product_a), other_source)

        # (2c) An EXACT duplicate of one logical movement: rejected BY THE
        # DATABASE with a unique violation.
        async def _duplicate() -> None:
            async with maintenance_session(settings) as session:
                await session.execute(
                    text(
                        "INSERT INTO inventory_stock_ledger"
                        " (id, tenant_id, warehouse_id, product_id, direction,"
                        " quantity, entry_kind, source_type, source_id,"
                        " receipt_id, shipment_id)"
                        " VALUES (gen_random_uuid(), :tid, :wid, :pid, 1, :qty,"
                        " 'receipt', 'inventory.receipt', :sid, NULL, NULL)"
                    ),
                    {
                        "tid": str(a.tenant_id),
                        "wid": warehouse_id,
                        "pid": product_a,
                        "qty": "2.5",
                        "sid": str(source_id),
                    },
                )

        with pytest.raises(Exception) as excinfo:
            _run(_duplicate())
        assert is_unique_violation(excinfo.value), excinfo.value

        async def _counts() -> tuple[int, int, int]:
            async with maintenance_session(settings) as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT"
                            " count(*) FILTER (WHERE source_id = :s1),"
                            " count(*) FILTER (WHERE source_id = :s2),"
                            " count(*) FILTER (WHERE product_id = :pid"
                            " AND source_id IN (:s1, :s2))"
                            " FROM inventory_stock_ledger"
                            " WHERE warehouse_id = :wid"
                        ),
                        {
                            "s1": str(source_id),
                            "s2": str(other_source),
                            "pid": product_a,
                            "wid": warehouse_id,
                        },
                    )
                ).first()
            assert row is not None
            return int(row[0]), int(row[1]), int(row[2])

        under_source, under_other, product_total = _run(_counts())
        assert under_source == 2  # distinct products coexist under one source
        assert under_other == 1  # same product, different source
        assert product_total == 2  # product A under both sources

        # (3) Cross-tenant substitution: tenant B's id with tenant A's
        # receipt/warehouse/product anchors (fresh source id, so the FK —
        # not the unique index — is the barrier under proof) — refused by
        # the composite foreign keys.
        async def _cross_tenant() -> None:
            async with maintenance_session(settings) as session:
                await session.execute(
                    text(
                        "INSERT INTO inventory_stock_ledger"
                        " (id, tenant_id, warehouse_id, product_id, direction,"
                        " quantity, entry_kind, source_type, source_id,"
                        " receipt_id, shipment_id)"
                        " VALUES (gen_random_uuid(), :tid, :wid, :pid, 1, '1',"
                        " 'receipt', 'inventory.receipt', :sid, :rid, NULL)"
                    ),
                    {
                        "tid": str(b.tenant_id),
                        "wid": warehouse_id,
                        "pid": product_a,
                        "sid": str(uuid.uuid4()),
                        "rid": receipt_id,
                    },
                )

        with pytest.raises(Exception) as excinfo:
            _run(_cross_tenant())
        sqlstate = getattr(getattr(excinfo.value, "orig", None), "sqlstate", None)
        assert sqlstate == "23503", (sqlstate, excinfo.value)


class _Allow:
    def require(self, permission: str) -> None:
        return None


class TestGateInventoryStockSearch:
    def test_search_is_literal_paged_warehouse_scoped_and_catalog_gated(
        self, inventory_world, inventory_tenants
    ):
        from pg_test_harness.tests.conftest import login_token, seed_user

        world = inventory_world
        warehouse = world.warehouse("FIND")
        other = world.warehouse("OTHER-FIND")
        matches = [world.product("SKU%1"), world.product("SKU%2")]
        ordinary = world.product("SKU-3")
        elsewhere = world.product("SKU%ELSEWHERE")
        world.receive(
            warehouse,
            [{"product_id": product, "quantity": "1.000001"} for product in [*matches, ordinary]],
        )
        world.receive(other, [{"product_id": elsewhere, "quantity": "2"}])
        path = f"/api/v1/inventory/warehouses/{warehouse}/stock-levels"

        def get(headers=world.auth, **params):
            return world.client.get(path, params=params, headers=headers)

        pages = []
        for offset in range(3):
            result = get(q=" sku% ", include_product=True, limit=1, offset=offset)
            assert result.status_code == 200, result.text
            pages.extend(result.json())
        assert [row["product_id"] for row in pages] == sorted(matches)
        assert {row["product"]["code"] for row in pages} == {"SKU%1", "SKU%2"}
        assert all(
            row["product"]["name"] == "Widget"
            and row["product"]["unit_of_measure"] == "pcs"
            and row["balance"] == "1.000001"
            and row["movement_count"] == "1"
            for row in pages
        )
        assert get(q="widget").status_code == 200
        assert {row["product_id"] for row in get(q="widget").json()} == {*matches, ordinary}
        assert all("product" not in row for row in get().json())

        account, _ = inventory_tenants
        email = "stock-search-reader@inven.test"
        seed_user(
            account.tenant_id,
            email=email,
            password="restricted-pw-1",
            display_name="Warehouse reader",
            permissions=("corebase.inventory.warehouse.read",),
        )
        headers = _auth(login_token(world.client, account.slug, email, "restricted-pw-1"))
        assert get(headers=headers).json() == get().json()
        assert get(headers=headers, q="widget").status_code == 403
        assert get(headers=headers, include_product=True).status_code == 403


class TestGateInventoryStockLocations:
    def test_exact_paged_balances_keep_history_and_require_both_reads(
        self, inventory_world, inventory_tenants
    ):
        from pg_test_harness.tests.conftest import login_token, provision_account, seed_user

        world = inventory_world
        zero = world.warehouse("LOC-A")
        full = world.warehouse("LOC-B")
        unrelated = world.warehouse("LOC-C")
        product = world.product("LOC-HISTORY")
        other_product = world.product("LOC-UNRELATED")
        one = [{"product_id": product, "quantity": "1"}]
        world.receive(zero, one)
        assert world.ship(zero, one).status_code == 201
        world.receive(full, [{"product_id": product, "quantity": "99999999999999.000001"}])
        world.receive(unrelated, [{"product_id": other_product, "quantity": "2"}])
        for resource, item in (("warehouses", zero), ("products", product)):
            archived = world.client.post(
                f"/api/v1/inventory/{resource}/{item}/deactivate", json={}, headers=world.auth
            )
            assert archived.status_code == 204, archived.text
        path = f"/api/v1/inventory/products/{product}/stock-locations"

        first, second, end = [
            world.client.get(path, params={"limit": 1, "offset": offset}, headers=world.auth)
            for offset in range(3)
        ]
        assert [page.status_code for page in (first, second, end)] == [200, 200, 200]
        assert [(row["id"], Decimal(row["balance"])) for row in first.json()] == [
            (zero, Decimal(0))
        ]
        assert first.json()[0]["deactivated_at"]
        assert second.json() == [
            {
                "id": full,
                "code": "LOC-B",
                "name": "Main Warehouse",
                "deactivated_at": None,
                "balance": "99999999999999.000001",
            }
        ]
        assert end.json() == []
        empty = world.product("LOC-EMPTY")
        empty_path = f"/api/v1/inventory/products/{empty}/stock-locations"
        response = world.client.get(empty_path, headers=world.auth)
        assert response.status_code == 200 and response.json() == []

        account, _ = inventory_tenants
        for grant in ("catalog", "warehouse"):
            email = f"stock-location-{grant}@inven.test"
            seed_user(
                account.tenant_id,
                email=email,
                password="restricted-pw-1",
                display_name=f"{grant.title()} reader",
                permissions=(f"corebase.inventory.{grant}.read",),
            )
            auth = _auth(login_token(world.client, account.slug, email, "restricted-pw-1"))
            assert world.client.get(path, headers=auth).status_code == 403

        other = provision_account("stock-location")
        other_client = _make_inventory_client()
        other_auth = _auth(
            login_token(other_client, other.slug, other.admin_email, other.admin_password)
        )
        _register_module(other_client, other_auth)
        foreign = other_client.get(path, headers=other_auth)
        missing = other_client.get(
            f"/api/v1/inventory/products/{uuid.uuid4()}/stock-locations", headers=other_auth
        )
        assert foreign.status_code == missing.status_code == 404
        assert foreign.json() == missing.json()


class TestGateInventoryRetrySafety:
    def test_count_rejects_stale_snapshot_even_when_balance_matches(self, inventory_world):
        world = inventory_world
        warehouse = world.warehouse("COUNT-STALE")
        product = world.product("COUNT-STALE")
        one = [{"product_id": product, "quantity": "1"}]
        world.receive(warehouse, [{"product_id": product, "quantity": "5.000001"}])
        levels = f"/api/v1/inventory/warehouses/{warehouse}/stock-levels?product_id={product}"
        first = world.client.get(levels, headers=world.auth).json()[0]
        world.receive(warehouse, one)
        assert world.ship(warehouse, one).status_code == 201
        latest = world.client.get(levels, headers=world.auth).json()[0]
        assert first["balance"] == latest["balance"]
        assert first["movement_count"] != latest["movement_count"]

        path = "/api/v1/inventory/stock-counts"
        headers = {**world.auth, "Idempotency-Key": str(uuid.uuid4())}
        body = {
            "warehouse_id": warehouse,
            "product_id": product,
            "counted_quantity": "3",
            "movement_count": first["movement_count"],
            "reason": "Physical stocktake",
        }
        stale = world.client.post(path, json=body, headers=headers)
        assert stale.status_code == 409, stale.text
        assert "Stock moved" in stale.json()["detail"]
        assert Decimal(world.balance(warehouse, product)) == Decimal("5.000001")
        body["movement_count"] = latest["movement_count"]
        saved = world.client.post(path, json=body, headers=headers)
        assert saved.status_code == 201, saved.text
        replay = world.client.post(path, json=body, headers=headers)
        assert replay.status_code == 200, replay.text
        assert replay.json() == saved.json()
        changed = world.client.post(path, json={**body, "counted_quantity": "4"}, headers=headers)
        assert changed.status_code == 409, changed.text
        detail = world.client.get(path + "/" + saved.json()["id"], headers=world.auth).json()
        assert Decimal(detail["previous_quantity"]) == Decimal("5.000001")
        assert Decimal(detail["counted_quantity"]) == 3
        assert Decimal(detail["difference"]) == Decimal("-2.000001")
        assert Decimal(world.balance(warehouse, product)) == 3
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse}/ledger", headers=world.auth
        ).json()
        assert len([entry for entry in entries if entry["source_id"] == saved.json()["id"]]) == 1

    def test_zero_count_without_change_is_recorded_without_a_stock_entry(self, inventory_world):
        world = inventory_world
        warehouse = world.warehouse("COUNT-ZERO")
        product = world.product("COUNT-ZERO")
        path = "/api/v1/inventory/stock-counts"
        headers = {**world.auth, "Idempotency-Key": str(uuid.uuid4())}
        body = {
            "warehouse_id": warehouse,
            "product_id": product,
            "counted_quantity": "0",
            "movement_count": "0",
            "reason": "Shelf confirmed empty",
        }
        invalid = world.client.post(path, json={**body, "counted_quantity": "-1"}, headers=headers)
        assert invalid.status_code == 422, invalid.text
        zero = world.client.post(path, json=body, headers=headers)
        assert zero.status_code == 201, zero.text
        detail = world.client.get(path + "/" + zero.json()["id"], headers=world.auth).json()
        assert Decimal(detail["difference"]) == 0
        ledger = f"/api/v1/inventory/warehouses/{warehouse}/ledger"
        assert world.client.get(ledger, headers=world.auth).json() == []
        positive = world.client.post(
            path,
            json={**body, "counted_quantity": "0.000001", "reason": "Found one fraction"},
            headers={**world.auth, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert positive.status_code == 201, positive.text
        assert Decimal(world.balance(warehouse, product)) == Decimal("0.000001")
        entries = world.client.get(ledger, headers=world.auth).json()
        assert len(entries) == 1 and entries[0]["direction"] == 1

    def test_count_waits_for_an_in_flight_receipt_before_checking_revision(self, inventory_world):
        import asyncio

        from corebase_contracts import Actor
        from corebase_core import AuditService, tenant_session
        from corebase_inventory import StockError, StockService

        world = inventory_world
        warehouse = uuid.UUID(world.warehouse("COUNT-RACE"))
        product = uuid.UUID(world.product("COUNT-RACE"))
        world.receive(str(warehouse), [{"product_id": str(product), "quantity": "5"}])

        async def race() -> None:
            actor = Actor(type="user", id="count-race")
            worker_pid: asyncio.Future[int] = asyncio.get_running_loop().create_future()

            async def submit_count() -> None:
                with pytest.raises(StockError, match="Stock moved"):
                    async with tenant_session(world.settings, world.tenant_id) as session:
                        pid = await session.scalar(text("SELECT pg_backend_pid()"))
                        worker_pid.set_result(int(pid))
                        await StockService(session).record_count(
                            tenant_id=world.tenant_id,
                            policy=_Allow(),  # type: ignore[arg-type]
                            audit=AuditService(session),
                            actor=actor,
                            actor_id=actor.id,
                            warehouse_id=warehouse,
                            product_id=product,
                            counted_quantity=Decimal("2"),
                            expected_movement_count=1,
                            reason="Concurrent count",
                            request_key=uuid.uuid4(),
                        )

            task: asyncio.Task[None] | None = None
            try:
                async with tenant_session(world.settings, world.tenant_id) as receipt_session:
                    await StockService(receipt_session).receive(
                        tenant_id=world.tenant_id,
                        policy=_Allow(),  # type: ignore[arg-type]
                        audit=AuditService(receipt_session),
                        actor=actor,
                        actor_id=actor.id,
                        warehouse_id=warehouse,
                        lines=[{"product_id": product, "quantity": "1.000001"}],
                    )
                    task = asyncio.create_task(submit_count())
                    async with asyncio.timeout(10):
                        pid = await worker_pid
                        while True:
                            # Clear the statistics snapshot before inspecting the worker again.
                            await receipt_session.execute(text("SELECT pg_stat_clear_snapshot()"))
                            wait = await receipt_session.scalar(
                                text("SELECT wait_event FROM pg_stat_activity WHERE pid = :pid"),
                                {"pid": pid},
                            )
                            if wait == "advisory":
                                break
                            if task.done():
                                await task
                                pytest.fail("Count finished before the receipt committed")
                            await asyncio.sleep(0.02)
                await asyncio.wait_for(task, timeout=10)
            finally:
                if task is not None and not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        _run(race())
        assert Decimal(world.balance(str(warehouse), str(product))) == Decimal("6.000001")

    def test_transfer_is_atomic_and_retry_safe(self, inventory_world):
        world = inventory_world
        source = world.warehouse("TRF-SOURCE")
        destination = world.warehouse("TRF-DEST")
        first = world.product("TRF-P1")
        second = world.product("TRF-P2")
        world.receive(source, [{"product_id": first, "quantity": "7.000001"}])
        body = {
            "source_warehouse_id": source,
            "destination_warehouse_id": destination,
            "note": "Replenish the second warehouse",
            "lines": [
                {"product_id": first, "quantity": "5.000001"},
                {"product_id": second, "quantity": "1"},
            ],
        }
        headers = {**world.auth, "Idempotency-Key": str(uuid.uuid4())}
        path = "/api/v1/inventory/transfers"
        unavailable = world.client.post(path, json=body, headers=headers)
        assert unavailable.status_code == 409, unavailable.text
        assert Decimal(world.balance(source, first)) == Decimal("7.000001")
        assert Decimal(world.balance(destination, first)) == 0
        assert world.client.get(path, headers=world.auth).json() == []
        world.receive(source, [{"product_id": second, "quantity": "2"}])
        created = world.client.post(path, json=body, headers=headers)
        assert created.status_code == 201, created.text
        assert created.json()["number"] == "TRF-00000001"
        replay = world.client.post(path, json=body, headers=headers)
        assert replay.status_code == 200, replay.text
        assert replay.json() == created.json()
        changed = world.client.post(path, json={**body, "note": "Different note"}, headers=headers)
        assert changed.status_code == 409, changed.text
        detail = world.client.get(path + "/" + created.json()["id"], headers=world.auth)
        assert detail.status_code == 200, detail.text
        assert detail.json()["source_warehouse_id"] == source
        assert detail.json()["destination_warehouse_id"] == destination
        assert len(detail.json()["lines"]) == 2
        assert Decimal(world.balance(source, first)) == Decimal("2")
        assert Decimal(world.balance(destination, first)) == Decimal("5.000001")
        assert Decimal(world.balance(source, second)) == 1
        assert Decimal(world.balance(destination, second)) == 1
        for warehouse, entry_kind in [(source, "transfer_out"), (destination, "transfer_in")]:
            ledger = world.client.get(
                f"/api/v1/inventory/warehouses/{warehouse}/ledger", headers=world.auth
            ).json()
            entries = [row for row in ledger if row["source_id"] == created.json()["id"]]
            assert [row["entry_kind"] for row in entries] == [entry_kind, entry_kind]

        async def check_trails() -> None:
            from corebase_core import tenant_session

            async with tenant_session(world.settings, world.tenant_id, commit=False) as session:
                params = {"id": created.json()["id"]}
                assert (
                    await session.scalar(
                        text("SELECT count(*) FROM audit_log WHERE resource_id = :id"), params
                    )
                    == 1
                )
                assert (
                    await session.scalar(
                        text(
                            "SELECT count(*) FROM event_outbox WHERE payload->>'transfer_id' = :id"
                        ),
                        params,
                    )
                    == 1
                )

        _run(check_trails())

    def test_transfer_and_shipment_cannot_spend_the_same_stock(self, inventory_world):
        import asyncio

        from corebase_contracts import Actor
        from corebase_core import AuditService, tenant_session
        from corebase_inventory import StockError, StockService

        world = inventory_world
        source = world.warehouse("TRF-RACE-FROM")
        destination = world.warehouse("TRF-RACE-TO")
        product = world.product("TRF-RACE-P")
        world.receive(source, [{"product_id": product, "quantity": "10"}])

        async def race() -> list[str]:
            start = asyncio.Barrier(2)

            async def attempt(kind: str) -> str:
                try:
                    async with tenant_session(world.settings, world.tenant_id) as session:
                        service = StockService(session)
                        options: dict[str, Any] = {
                            "tenant_id": world.tenant_id,
                            "actor": Actor(type="user", id="transfer-race"),
                            "actor_id": "transfer-race",
                            "audit": AuditService(session),
                            "policy": _Allow(),
                            "lines": [{"product_id": uuid.UUID(product), "quantity": "8"}],
                        }
                        await start.wait()
                        if kind == "transfer":
                            await service.transfer(
                                source_warehouse_id=uuid.UUID(source),
                                destination_warehouse_id=uuid.UUID(destination),
                                request_key=uuid.uuid4(),
                                **options,
                            )
                        else:
                            await service.ship(warehouse_id=uuid.UUID(source), **options)
                    return kind
                except StockError as exc:
                    assert "insufficient stock" in str(exc).lower(), exc
                    return "rejected"

            return list(
                await asyncio.wait_for(
                    asyncio.gather(attempt("transfer"), attempt("shipment")), timeout=30
                )
            )

        outcomes = _run(race())
        assert outcomes.count("rejected") == 1
        assert Decimal(world.balance(source, product)) == 2
        assert Decimal(world.balance(destination, product)) == (8 if "transfer" in outcomes else 0)

    @pytest.mark.parametrize("kind", ["receipts", "shipments"])
    def test_same_key_replay_conflict_and_cancelled_replay(self, inventory_world, kind):
        world = inventory_world
        warehouse = world.warehouse("RETRY-" + kind)
        product = world.product("RETRY-" + kind)
        if kind == "shipments":
            world.receive(warehouse, [{"product_id": product, "quantity": "10"}])
        body = {
            "warehouse_id": warehouse,
            "lines": [{"product_id": product, "quantity": "2.000001"}],
        }
        headers = {**world.auth, "Idempotency-Key": str(uuid.uuid4())}
        path = "/api/v1/inventory/" + kind
        first = world.client.post(path, json=body, headers=headers)
        assert first.status_code == 201, first.text
        original_balance = world.balance(warehouse, product)
        replay = world.client.post(path, json=body, headers=headers)
        assert replay.status_code == 200, replay.text
        assert replay.json() == first.json()
        assert world.balance(warehouse, product) == original_balance
        changed = {**body, "lines": [{"product_id": product, "quantity": "2.000002"}]}
        conflict = world.client.post(path, json=changed, headers=headers)
        assert conflict.status_code == 409, conflict.text
        cancelled = world.client.post(
            path + "/" + first.json()["id"] + "/cancel", json={}, headers=world.auth
        )
        assert cancelled.status_code == 204, cancelled.text
        balance_after_cancel = world.balance(warehouse, product)
        replay = world.client.post(path, json=body, headers=headers)
        assert replay.status_code == 200, replay.text
        assert replay.json() == first.json()
        assert world.balance(warehouse, product) == balance_after_cancel
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse}/ledger", headers=world.auth
        ).json()
        assert len([e for e in entries if e["source_id"] == first.json()["id"]]) == 2

    def test_failed_shipment_key_can_retry_after_restock(self, inventory_world):
        world = inventory_world
        warehouse = world.warehouse("RETRY-ROLLBACK")
        product = world.product("RETRY-ROLLBACK")
        body = {"warehouse_id": warehouse, "lines": [{"product_id": product, "quantity": "3"}]}
        headers = {**world.auth, "Idempotency-Key": str(uuid.uuid4())}
        path = "/api/v1/inventory/shipments"
        failed = world.client.post(path, json=body, headers=headers)
        assert failed.status_code == 409, failed.text
        world.receive(warehouse, [{"product_id": product, "quantity": "5"}])
        saved = world.client.post(path, json=body, headers=headers)
        assert saved.status_code == 201, saved.text
        assert Decimal(world.balance(warehouse, product)) == Decimal("2")
        replay = world.client.post(path, json=body, headers=headers)
        assert replay.status_code == 200, replay.text
        assert replay.json() == saved.json()
        assert Decimal(world.balance(warehouse, product)) == Decimal("2")

    @pytest.mark.parametrize("kind", ["receipt", "shipment"])
    def test_concurrent_same_key_applies_once(self, inventory_world, kind):
        world = inventory_world
        warehouse = world.warehouse("KEY-RACE-" + kind)
        product = world.product("KEY-RACE-" + kind)
        if kind == "shipment":
            world.receive(warehouse, [{"product_id": product, "quantity": "10"}])
        key = uuid.uuid4()
        start = threading.Barrier(4)
        outcomes: list[Any] = []
        lock = threading.Lock()

        def worker():
            from pg_test_harness import run_isolated

            async def attempt():
                from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

                from corebase_contracts import Actor
                from corebase_core import AuditService
                from corebase_inventory import StockService

                dsn = world.settings.database_url.get_secret_value().replace(
                    "postgresql://", "postgresql+psycopg://"
                )
                engine = create_async_engine(dsn)
                try:
                    start.wait(timeout=30)
                    async with async_sessionmaker(engine)() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(world.tenant_id)},
                        )
                        method = (
                            StockService(session).receive
                            if kind == "receipt"
                            else StockService(session).ship
                        )
                        result = await method(
                            tenant_id=world.tenant_id,
                            policy=_Allow(),  # type: ignore[arg-type]
                            audit=AuditService(session),
                            actor=Actor(type="user", id="key-race"),
                            actor_id="key-race",
                            request_key=key,
                            warehouse_id=uuid.UUID(warehouse),
                            lines=[{"product_id": uuid.UUID(product), "quantity": "3"}],
                        )
                        await session.commit()
                        with lock:
                            outcomes.append(result)
                finally:
                    await engine.dispose()

            try:
                run_isolated(attempt())
            except Exception as exc:
                with lock:
                    outcomes.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        assert not any(thread.is_alive() for thread in threads)
        assert len(outcomes) == 4
        assert all(isinstance(result, dict) for result in outcomes), outcomes
        assert len({result[kind + "_id"] for result in outcomes}) == 1
        assert sum(bool(result.get("replayed")) for result in outcomes) == 3
        assert Decimal(world.balance(warehouse, product)) == Decimal(
            "3" if kind == "receipt" else "7"
        )
        movement_id = outcomes[0][kind + "_id"]
        entries = world.client.get(
            f"/api/v1/inventory/warehouses/{warehouse}/ledger", headers=world.auth
        ).json()
        assert len([entry for entry in entries if entry["source_id"] == str(movement_id)]) == 1

    def test_catalog_search_is_literal_bounded_and_active(self, inventory_world):
        world = inventory_world
        product = world.product("LOOKUP%_literal")
        other = world.product("LOOKUPxxliteral")
        response = world.client.get(
            "/api/v1/inventory/products",
            params={"q": "%_", "limit": 1, "active_only": True},
            headers=world.auth,
        )
        assert response.status_code == 200, response.text
        assert [row["id"] for row in response.json()] == [product]
        assert other != product
        response = world.client.get("/api/v1/inventory/products?limit=1", headers=world.auth)
        assert response.status_code == 200, response.text
        assert len(response.json()) == 1

    def test_warehouse_company_binding_and_default_numbering(self, inventory_world):
        world = inventory_world
        company, branch = _seed_org(world.settings, world.tenant_id)
        mismatch = world.client.post(
            "/api/v1/inventory/warehouses",
            json={
                "company_id": world.company_id,
                "branch_id": branch,
                "code": "WRONG-BINDING",
                "name": "Wrong",
            },
            headers=world.auth,
        )
        assert mismatch.status_code == 409, mismatch.text
        warehouse = world.client.post(
            "/api/v1/inventory/warehouses",
            json={
                "company_id": company,
                "branch_id": branch,
                "code": "DEFAULT-SERIES",
                "name": "Fresh company",
            },
            headers=world.auth,
        )
        assert warehouse.status_code == 201, warehouse.text
        product = world.product("DEFAULT-NUMBERING")
        body = {
            "warehouse_id": warehouse.json()["id"],
            "lines": [{"product_id": product, "quantity": "5"}],
        }
        wrong = world.client.post(
            "/api/v1/inventory/receipts",
            json={**body, "company_id": world.company_id},
            headers=world.auth,
        )
        assert wrong.status_code == 409, wrong.text
        receipt = world.client.post("/api/v1/inventory/receipts", json=body, headers=world.auth)
        assert receipt.status_code == 201, receipt.text
        assert receipt.json()["number"] == "GRN-00000001"
        shipment = world.client.post("/api/v1/inventory/shipments", json=body, headers=world.auth)
        assert shipment.status_code == 201, shipment.text
        assert shipment.json()["number"] == "SHIP-00000001"
        detail = world.client.get(
            "/api/v1/inventory/receipts/" + receipt.json()["id"], headers=world.auth
        )
        assert detail.json()["company_id"] == company
        branches = world.client.get(
            "/api/v1/branches",
            params={"company_id": company, "branch_id": branch},
            headers=world.auth,
        )
        assert branches.status_code == 200, branches.text
        assert [row["id"] for row in branches.json()] == [branch]
        assert (
            world.client.get(
                "/api/v1/branches",
                params={"company_id": world.company_id, "branch_id": branch},
                headers=world.auth,
            ).json()
            == []
        )

    def test_missing_and_foreign_stock_views_are_indistinguishable(
        self, inventory_world, inventory_tenants
    ):
        world = inventory_world
        _a, other = inventory_tenants
        from corebase_core.db import maintenance_session

        foreign = uuid.uuid4()

        async def seed():
            company, branch = uuid.uuid4(), uuid.uuid4()
            async with maintenance_session(world.settings) as session:
                await session.execute(
                    text("INSERT INTO companies (id, tenant_id, name) VALUES (:c, :t, 'Other')"),
                    {"c": company, "t": other.tenant_id},
                )
                await session.execute(
                    text(
                        "INSERT INTO branches (id, tenant_id, company_id, name)"
                        " VALUES (:b, :t, :c, 'Other')"
                    ),
                    {"b": branch, "t": other.tenant_id, "c": company},
                )
                await session.execute(
                    text(
                        "INSERT INTO inventory_warehouses"
                        " (id, tenant_id, branch_id, company_id, code, name)"
                        " VALUES (:w, :t, :b, :c, 'OTHER', 'Other')"
                    ),
                    {"w": foreign, "t": other.tenant_id, "b": branch, "c": company},
                )

        _run(seed())
        for suffix in ["stock-levels", "ledger"]:
            responses = [
                world.client.get(
                    f"/api/v1/inventory/warehouses/{warehouse}/{suffix}", headers=world.auth
                )
                for warehouse in [foreign, uuid.uuid4()]
            ]
            assert [response.status_code for response in responses] == [404, 404]
            assert responses[0].json() == responses[1].json()


def test_inventory_ledger_filters_movement_type_before_pagination(inventory_world):
    world = inventory_world
    warehouse = world.warehouse("MOVEMENT-FILTER")
    elsewhere = world.warehouse("MOVEMENT-ELSEWHERE")
    product = world.product("MOVEMENT-FILTER")
    other_product = world.product("MOVEMENT-OTHER")
    line = {"product_id": product, "quantity": "1.000001"}
    receipt = world.receive(warehouse, [line])
    canceled = world.client.post(
        f"/api/v1/inventory/receipts/{receipt['id']}/cancel", json={}, headers=world.auth
    )
    assert canceled.status_code == 204, canceled.text
    latest = world.receive(warehouse, [line])
    assert world.ship(warehouse, [line]).status_code == 201
    world.receive(warehouse, [{"product_id": other_product, "quantity": "2"}])
    world.receive(elsewhere, [line])
    path = f"/api/v1/inventory/warehouses/{warehouse}/ledger"

    def get(**params):
        return world.client.get(path, params={"product_id": product, **params}, headers=world.auth)

    all_rows = get(newest_first=True).json()
    assert [row["entry_kind"] for row in all_rows] == [
        "shipment",
        "receipt",
        "receipt_reversal",
        "receipt",
    ]
    assert all_rows[1]["receipt_id"] == latest["id"]
    pages = [
        get(movement_type="receipt", newest_first=True, limit=1, offset=offset)
        for offset in range(4)
    ]
    assert all(page.status_code == 200 for page in pages)
    assert [row for page in pages for row in page.json()] == all_rows[1:]
    assert get(movement_type="shipment").json() == all_rows[:1]
    assert get(movement_type="transfer").json() == []
    assert get(movement_type="unknown").status_code == 422


def test_inventory_ledger_filters_timestamp_boundaries_before_pagination(inventory_world):
    from datetime import datetime, timedelta, timezone

    world = inventory_world
    warehouse = world.warehouse("MOVEMENT-DATES")
    product = world.product("MOVEMENT-DATES")
    line = {"product_id": product, "quantity": "1"}
    world.receive(warehouse, [line])
    world.receive(warehouse, [line])
    assert world.ship(warehouse, [line]).status_code == 201
    path = f"/api/v1/inventory/warehouses/{warehouse}/ledger"

    def get(**params):
        return world.client.get(path, params={"product_id": product, **params}, headers=world.auth)

    all_rows = get().json()
    assert len(all_rows) == 3
    local = timezone(timedelta(hours=4))
    first, second, third = [
        datetime.fromisoformat(row["created_at"]).astimezone(local).isoformat() for row in all_rows
    ]
    selected = get(
        created_from=second,
        created_before=third,
        newest_first=True,
        movement_type="receipt",
        limit=1,
    )
    assert selected.status_code == 200, selected.text
    assert selected.json() == [all_rows[1]]
    assert get(created_before=second).json() == all_rows[:1]
    assert get(created_from=third).json() == all_rows[-1:]
    assert get(created_from=second, created_before=first).status_code == 422
    assert get(created_from=second, created_before=second).status_code == 422
    assert get(created_from="2026-11-10T12:00:00").status_code == 422
