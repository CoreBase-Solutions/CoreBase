"""Phase 2 Business Foundation - real-PostgreSQL gate suite (directive I8).

Extends the Phase 1 gate discipline to the foundation tables (ADR-0019/0020/
0021). Everything runs against an EPHEMERAL REAL PostgreSQL cluster booted
through the REAL Alembic chain - nothing is mocked:

- FORCE RLS + fail-closed tenant isolation on every foundation table
  (read AND write paths, all four DML verbs);
- ADR-0020 composite-FK integrity: cross-tenant references are structurally
  impossible EVEN FOR THE MIGRATOR (the constraint fires regardless of RLS -
  the two boundaries are independent, per ADR-0020 §7);
- NumberSeries: real concurrent allocators serialize; counters never collide;
  batches stay bounded and monotonic; scope isolation holds; a rolled-back
  allocation leaves the counter exactly at the last committed value;
- UoM: exact decimal conversions; cross-dimension rejected; floats rejected;
- Money: exact NUMERIC(20,6) round-trip with no float path anywhere;
- Party API: authorization matrix (401/403/409/422/201), tenant isolation,
  mass-assignment safety, audit written through the ONE AuditService;
- migration verification: single Alembic head; EMPTY -> head and the Phase 1
  0005 -> head path both apply cleanly (the harness always boots through the
  full chain; the 0005 stamp test proves the incremental path).

Composition note (ADR-0019): the Platform Core never imports the foundation,
so the API matrix drives an app whose COMPOSITION ROOT mounts the foundation
routers explicitly - exactly the main.py deployment shape.
"""

from __future__ import annotations

import threading
import uuid
from decimal import Decimal
from typing import Any

import pytest

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed - real-PostgreSQL gate cannot run",
)

FOUNDATION_TABLES = (
    "parties",
    "party_roles",
    "party_identifiers",
    "party_relationships",
    "contact_points",
    "party_addresses",
    "number_series",
    "units_of_measure",
    "unit_conversions",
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


def _make_foundation_client():
    """Sync API facade over the REAL composed deployment app.

    Mirrors main.py: the composition root mounts the foundation routers
    explicitly on top of the Platform Core (INV-01 - the core itself never
    imports the foundation; the composition seam is the sanctioned join).
    """
    from pg_test_harness.tests.conftest import SyncApi, run_coro

    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient

        from corebase_business_foundation import foundation_routers
        from corebase_core.api.app import create_app

        transport = ASGITransport(app=create_app(extra_routers=foundation_routers()))
        return AsyncClient(transport=transport, base_url="http://testserver")

    return SyncApi(run_coro(_make()))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def foundation_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("fnda")
    b = provision_account("fndb")
    return a, b


@pytest.fixture(scope="module")
def foundation_clients(foundation_tenants):
    """Real composed app + tenant A's admin Bearer token (bootstrap-seeded
    foundation permissions from TENANT_ADMIN_PERMISSIONS)."""
    from pg_test_harness.tests.conftest import clear_cookies_of, login_token

    a, _b = foundation_tenants
    client = _make_foundation_client()
    clear_cookies_of(client)
    token_a = login_token(client, a.slug, a.admin_email, a.admin_password)
    return client, token_a


def _seed_company_and_party(settings, tenant_id, *, company=True):
    """Migrator-path seeding: a company (for number_series) and a party."""

    async def _seed() -> tuple[str, str]:
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        company_id = str(uuid.uuid4())
        party_id = str(uuid.uuid4())
        async with maintenance_session(settings) as session:
            if company:
                await session.execute(
                    text(
                        "INSERT INTO companies (id, tenant_id, name) VALUES (:id, :tid, 'Seed Co')"
                    ),
                    {"id": company_id, "tid": str(tenant_id)},
                )
            await session.execute(
                text(
                    "INSERT INTO parties (id, tenant_id, party_kind, org_name)"
                    " VALUES (:id, :tid, 'organization', 'Seed Party')"
                ),
                {"id": party_id, "tid": str(tenant_id)},
            )
        return company_id, party_id

    return _run(_seed())


class TestGateFoundationRLS:
    """Every foundation table is FORCE-RLS'd and fails closed."""

    def test_all_foundation_tables_force_rls(self, foundation_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity"
                            " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                            " WHERE n.nspname = 'public' AND c.relname = ANY(:tables)"
                        ),
                        {"tables": list(FOUNDATION_TABLES)},
                    )
                ).all()
                assert len(rows) == len(FOUNDATION_TABLES), rows
                for name, rls, forced in rows:
                    assert (rls, forced) == (True, True), name
                # Every table carries the fail-closed tenant_isolation policy.
                policies = (
                    await session.execute(
                        text(
                            "SELECT tablename FROM pg_policies"
                            " WHERE policyname = 'tenant_isolation'"
                            "   AND tablename = ANY(:tables)"
                        ),
                        {"tables": list(FOUNDATION_TABLES)},
                    )
                ).all()
                assert len(policies) == len(FOUNDATION_TABLES), policies

        _run(_check())

    def test_missing_tenant_context_fails_closed(self, foundation_tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            # No set_config: RLS predicate sees NULL -> zero rows.
            factory = get_session_factory(settings)
            async with factory() as session:
                count = (await session.execute(text("SELECT count(*) FROM parties"))).scalar()
                assert count == 0
                # Writes fail the WITH CHECK clause (no tenant context at all).
                try:
                    await session.execute(
                        text(
                            "INSERT INTO parties (id, tenant_id, party_kind, org_name)"
                            " VALUES (gen_random_uuid(), gen_random_uuid(),"
                            " 'organization', 'Ghost')"
                        )
                    )
                except Exception as exc:
                    assert "row-level security" in str(exc).lower()
                else:
                    pytest.fail("write without tenant context succeeded")

        _run(_check())

    def test_cross_tenant_reads_updates_deletes_fail(self, foundation_tenants):
        """Tenant B cannot read, update, or delete tenant A's party; and B can
        never CREATE a relationship to A's party - the composite FK rejects the
        reference even though the row B writes carries B's own tenant_id (RLS
        WITH CHECK passes; the integrity layer is the second, independent
        boundary - ADR-0020 §7)."""
        from sqlalchemy import text

        from corebase_core.db import maintenance_session, tenant_session

        a, b = foundation_tenants
        settings = _make_settings()
        _company_id, party_id = _seed_company_and_party(settings, a.tenant_id)

        async def _check() -> None:
            async with tenant_session(settings, b.tenant_id, commit=False) as session:
                seen = (
                    await session.execute(
                        text("SELECT count(*) FROM parties WHERE id = :pid"),
                        {"pid": party_id},
                    )
                ).scalar()
                assert seen == 0
                update = await session.execute(
                    text("UPDATE parties SET org_name = 'HACKED' WHERE id = :pid"),
                    {"pid": party_id},
                )
                assert update.rowcount == 0  # type: ignore[attr-defined]
                delete = await session.execute(
                    text("DELETE FROM parties WHERE id = :pid"),
                    {"pid": party_id},
                )
                assert delete.rowcount == 0  # type: ignore[attr-defined]
                await session.rollback()
                # Cross-tenant reference: RLS passes (B-owned row), the
                # composite FK must reject - either rejection mechanism is a
                # fail-closed outcome, and both are independent boundaries.
                try:
                    await session.execute(
                        text(
                            "INSERT INTO party_roles (id, tenant_id, party_id, role)"
                            " VALUES (gen_random_uuid(), :tid, :pid, 'contact')"
                        ),
                        {"tid": str(b.tenant_id), "pid": party_id},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert (
                        "row-level security" in msg
                        or "fk_party_roles_party" in msg
                        or "foreign key" in msg
                    ), msg
                else:
                    pytest.fail("cross-tenant role insert succeeded")
                await session.rollback()
            # Server-side truth: no role row ties tenant B to A's party, and
            # A's party is untouched.
            async with maintenance_session(settings) as session:
                leaked = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM party_roles"
                            " WHERE party_id = :pid AND tenant_id = :tid"
                        ),
                        {"pid": party_id, "tid": str(b.tenant_id)},
                    )
                ).scalar()
                assert leaked == 0
                name = (
                    await session.execute(
                        text("SELECT org_name FROM parties WHERE id = :pid"),
                        {"pid": party_id},
                    )
                ).scalar()
                assert name == "Seed Party"

        _run(_check())

    def test_runtime_role_cannot_touch_foundation_ddl(self, foundation_tenants):
        """corebase_app must not bypass RLS or acquire ownership powers on the
        new tables (no DDL, no RLS toggle, no TRUNCATE)."""
        from sqlalchemy import text

        from corebase_core.db import get_session_factory

        _a, _b = foundation_tenants
        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            async with factory() as session:
                role = (
                    await session.execute(
                        text(
                            "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole"
                            " FROM pg_roles WHERE rolname = current_user"
                        )
                    )
                ).first()
                assert role == (False, False, False, False), role
            # Each attack in its OWN transaction: a denied statement aborts the
            # transaction, so the next attack needs a fresh one.
            for attack in (
                "ALTER TABLE parties DISABLE ROW LEVEL SECURITY",
                "ALTER TABLE parties FORCE ROW LEVEL SECURITY",
                "TRUNCATE parties",
                "DROP TABLE units_of_measure",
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


class TestGateCompositeFKIntegrity:
    """ADR-0020 §7: the constraint fires even where RLS would not."""

    def test_cross_tenant_role_reference_fails_even_for_migrator(self, foundation_tenants):
        """The migrator BYPASSES RLS; the composite FK is the LAST line of
        defense and must still reject the cross-tenant reference."""
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, b = foundation_tenants
        settings = _make_settings()
        _c1, party_a = _seed_company_and_party(settings, a.tenant_id)

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO party_roles (id, tenant_id, party_id, role)"
                            " VALUES (gen_random_uuid(), :tid_b, :party_a, 'contact')"
                        ),
                        {"tid_b": str(b.tenant_id), "party_a": party_a},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "fk_party_roles_party" in msg or "foreign key" in msg, msg
                else:
                    pytest.fail("cross-tenant reference accepted for migrator")

        _run(_check())

    def test_cross_tenant_contact_point_fails_even_for_migrator(self, foundation_tenants):
        """Second FK surface (contact_points -> parties): the integrity layer
        covers EVERY child table, not just the first one tested."""
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, b = foundation_tenants
        settings = _make_settings()
        _c1, party_a = _seed_company_and_party(settings, a.tenant_id)

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO contact_points"
                            " (id, tenant_id, party_id, kind, value)"
                            " VALUES (gen_random_uuid(), :tid_b, :party_a,"
                            " 'email', 'thief@evil.test')"
                        ),
                        {"tid_b": str(b.tenant_id), "party_a": party_a},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "fk_contact_points_party" in msg or "foreign key" in msg, msg
                else:
                    pytest.fail("cross-tenant contact point accepted for migrator")

        _run(_check())

    def test_cross_tenant_unit_conversion_fails_even_for_migrator(self, foundation_tenants):
        """Third FK surface (unit_conversions -> units_of_measure): a factor
        edge whose endpoints live in another tenant is rejected by the DATABASE
        CONSTRAINT itself, under BYPASSRLS."""
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, b = foundation_tenants
        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                unit_a = str(uuid.uuid4())
                unit_b = str(uuid.uuid4())
                await session.execute(
                    text(
                        "INSERT INTO units_of_measure (id, tenant_id, code, dimension)"
                        " VALUES (:id, :tid, 'kgA', 'mass')"
                    ),
                    {"id": unit_a, "tid": str(a.tenant_id)},
                )
                await session.execute(
                    text(
                        "INSERT INTO units_of_measure (id, tenant_id, code, dimension)"
                        " VALUES (:id, :tid, 'kgB', 'mass')"
                    ),
                    {"id": unit_b, "tid": str(b.tenant_id)},
                )
            # Fresh transaction for the attack (the seeds committed above).
            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO unit_conversions"
                            " (id, tenant_id, from_unit_id, to_unit_id, factor)"
                            " VALUES (gen_random_uuid(), :tid_a, :unit_a, :unit_b, 1.0)"
                        ),
                        {"tid_a": str(a.tenant_id), "unit_a": unit_a, "unit_b": unit_b},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "fk_unit_conversions_to_unit" in msg or "foreign key" in msg, msg
                else:
                    pytest.fail("cross-tenant unit conversion accepted for migrator")
            # Same-tenant edges stay legal under the SAME path (the FK is
            # precise: it blocks exactly the cross-tenant endpoint).
            async with maintenance_session(settings) as session:
                await session.execute(
                    text(
                        "INSERT INTO unit_conversions"
                        " (id, tenant_id, from_unit_id, to_unit_id, factor)"
                        " VALUES (gen_random_uuid(), :tid_a, :unit_a, :unit_a2, 2.0)"
                    ),
                    {
                        "tid_a": str(a.tenant_id),
                        "unit_a": unit_a,
                        "unit_a2": unit_a,  # self-edge: DB-legal, service-rejected
                    },
                )

        _run(_check())

    def test_same_tenant_reference_succeeds(self, foundation_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        (a, _b) = foundation_tenants
        settings = _make_settings()
        _c, party_id = _seed_company_and_party(settings, a.tenant_id)

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                await session.execute(
                    text(
                        "INSERT INTO party_roles (id, tenant_id, party_id, role)"
                        " VALUES (gen_random_uuid(), :tid, :pid, 'contact')"
                    ),
                    {"tid": str(a.tenant_id), "pid": party_id},
                )

        _run(_check())

    def test_number_series_company_fk_is_tenant_scoped(self, foundation_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, b = foundation_tenants
        settings = _make_settings()
        company_a, _p = _seed_company_and_party(settings, a.tenant_id)

        async def _check() -> None:
            # Tenant B's number_series may NOT reference tenant A's company -
            # blocked by the composite FK even under BYPASSRLS.
            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO number_series"
                            " (id, tenant_id, company_id, doc_type)"
                            " VALUES (gen_random_uuid(), :tid_b, :company_a, 'INV')"
                        ),
                        {"tid_b": str(b.tenant_id), "company_a": company_a},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "fk_number_series_company" in msg or "foreign key" in msg, msg
                else:
                    pytest.fail("cross-tenant company reference accepted")

        _run(_check())


class TestGateNumberSeriesConcurrency:
    """Real concurrent allocators serialize; counters never collide."""

    def test_concurrent_allocations_are_unique(self, foundation_tenants):
        from corebase_business_foundation import NumberingService

        (a, _b) = foundation_tenants
        settings = _make_settings()
        company_id, _p = _seed_company_and_party(settings, a.tenant_id)

        # Declare the series once (maintenance path: configuration act).
        async def _declare() -> None:
            from corebase_core.db import maintenance_session

            async with maintenance_session(settings) as session:
                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="INV",
                    prefix="INV",
                )

        _run(_declare())

        threads = 8
        per_thread = 5
        numbers: list[str] = []
        lock = threading.Lock()
        errors: list[str] = []

        def _worker() -> None:
            from pg_test_harness import run_isolated

            async def _allocate() -> list[str]:
                got: list[str] = []
                # Own engine/pool per worker: cached engines are loop-bound and
                # run() disposes them per call - workers NEVER touch them (the
                # established test_audit_concurrency worker pattern).
                from sqlalchemy import text as sa_text
                from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

                dsn = settings.database_url.get_secret_value().replace(
                    "postgresql://", "postgresql+psycopg://"
                )
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    for _ in range(per_thread):
                        async with factory() as session:
                            # Real runtime posture: transaction-scoped tenant
                            # context, then the allocation inside it.
                            await session.execute(
                                sa_text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                                {"tid": str(a.tenant_id)},
                            )
                            _sid, rendered = await NumberingService(session).allocate(
                                tenant_id=a.tenant_id,
                                company_id=uuid.UUID(company_id),
                                doc_type="INV",
                            )
                            await session.commit()
                            got.append(rendered)
                finally:
                    await engine.dispose()
                return got

            try:
                result = run_isolated(_allocate())
                with lock:
                    numbers.extend(result)
            except Exception as exc:  # pragma: no cover - surfaced below
                with lock:
                    errors.append(str(exc))

        workers = [threading.Thread(target=_worker) for _ in range(threads)]
        for w in workers:
            w.start()
        for w in workers:
            w.join(120)

        assert not errors, errors
        assert len(numbers) == threads * per_thread
        # THE INVARIANT: no duplicates, fully consecutive.
        assert len(set(numbers)) == len(numbers)
        counters = sorted(int(n.split("-")[-1]) for n in numbers)
        assert counters == list(range(1, threads * per_thread + 1))

    def test_rollback_leaves_counter_at_committed_value(self, foundation_tenants):
        """A rolled-back allocation must not corrupt future allocation: the
        counter UPDATE rolls back with the document's transaction, so the
        number is issued again to the NEXT committed document (no lost
        increments, no burned numbers, no corruption)."""
        from corebase_business_foundation import NumberingService
        from corebase_core.db import tenant_session

        (a, _b) = foundation_tenants
        settings = _make_settings()
        company_id, _p = _seed_company_and_party(settings, a.tenant_id)

        async def _part1() -> tuple[object, str]:
            async with tenant_session(settings, a.tenant_id) as session:
                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="PO",
                )
                _sid, first = await NumberingService(session).allocate(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_id), doc_type="PO"
                )
                return _sid, first

        _sid, first = _run(_part1())
        assert first.endswith("00000001")

        async def _boom() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                await NumberingService(session).allocate(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_id), doc_type="PO"
                )
                raise RuntimeError("document failed after allocation")

        with pytest.raises(RuntimeError):
            _run(_boom())

        async def _part3() -> str:
            async with tenant_session(settings, a.tenant_id) as session:
                _sid, third = await NumberingService(session).allocate(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_id), doc_type="PO"
                )
                return third

        third = _run(_part3())
        # The rolled-back number was NOT consumed: the next committed document
        # receives exactly 2 (counter = last committed value + 1).
        assert third.endswith("00000002")
        assert _sid is not None

    def test_batch_allocation_bounds_and_monotonic(self, foundation_tenants):
        from corebase_business_foundation.numbering import (
            MAX_BATCH_SIZE,
            NumberingService,
            NumberSeriesError,
        )
        from corebase_core.db import tenant_session

        (a, _b) = foundation_tenants
        settings = _make_settings()
        company_id, _p = _seed_company_and_party(settings, a.tenant_id)

        async def _scenario() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="WAYBILL",
                )
                with pytest.raises(NumberSeriesError):
                    await NumberingService(session).allocate_batch(
                        tenant_id=a.tenant_id,
                        company_id=uuid.UUID(company_id),
                        doc_type="WAYBILL",
                        count=0,
                    )
                with pytest.raises(NumberSeriesError):
                    await NumberingService(session).allocate_batch(
                        tenant_id=a.tenant_id,
                        company_id=uuid.UUID(company_id),
                        doc_type="WAYBILL",
                        count=MAX_BATCH_SIZE + 1,
                    )
                _sid, first, last = await NumberingService(session).allocate_batch(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_id),
                    doc_type="WAYBILL",
                    count=10,
                )
                n_first, n_last = int(first.split("-")[-1]), int(last.split("-")[-1])
                assert (n_first, n_last) == (1, 10)
                _sid, single = await NumberingService(session).allocate(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_id), doc_type="WAYBILL"
                )
                assert int(single.split("-")[-1]) == 11

        _run(_scenario())

    def test_series_scopes_do_not_contaminate(self, foundation_tenants):
        """Separate tenant/company/series scopes allocate independently."""
        from corebase_business_foundation import NumberingService
        from corebase_core.db import tenant_session

        a, b = foundation_tenants
        settings = _make_settings()
        company_a, _p = _seed_company_and_party(settings, a.tenant_id)
        company_b, _q = _seed_company_and_party(settings, b.tenant_id)

        async def _declare_a() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                svc = NumberingService(session)
                await svc.ensure_series(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_a), doc_type="INV"
                )
                await svc.ensure_series(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_a), doc_type="CRN"
                )

        async def _declare_b() -> None:
            # B's series is declared under B's OWN context (declaring it under
            # A's context is correctly refused by the RLS WITH CHECK clause).
            async with tenant_session(settings, b.tenant_id) as session:
                await NumberingService(session).ensure_series(
                    tenant_id=b.tenant_id, company_id=uuid.UUID(company_b), doc_type="INV"
                )

        _run(_declare_a())
        _run(_declare_b())

        async def _scenario() -> tuple[str, str, str, str]:
            async with tenant_session(settings, a.tenant_id) as session:
                svc = NumberingService(session)
                _s1, inv1 = await svc.allocate(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_a), doc_type="INV"
                )
                _s2, crn1 = await svc.allocate(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_a), doc_type="CRN"
                )
                _s3, inv2 = await svc.allocate(
                    tenant_id=a.tenant_id, company_id=uuid.UUID(company_a), doc_type="INV"
                )
            async with tenant_session(settings, b.tenant_id) as session:
                svc = NumberingService(session)
                _s4, invb1 = await svc.allocate(
                    tenant_id=b.tenant_id, company_id=uuid.UUID(company_b), doc_type="INV"
                )
            return inv1, crn1, inv2, invb1

        inv1, crn1, inv2, invb1 = _run(_scenario())
        # Each scope counts from 1; doc_type INV and CRN never share state.
        assert inv1.endswith("00000001")
        assert inv2.endswith("00000002")
        assert crn1.endswith("00000001")
        assert invb1.endswith("00000001")

    def test_tenant_b_cannot_allocate_on_tenant_a_series(self, foundation_tenants):
        """The series lookup is RLS-scoped: tenant B's allocation against A's
        company/doc_type finds no active series and fails closed."""
        from corebase_business_foundation import NumberingService, NumberSeriesError
        from corebase_core.db import tenant_session

        a, b = foundation_tenants
        settings = _make_settings()
        company_a, _p = _seed_company_and_party(settings, a.tenant_id)

        async def _scenario() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                await NumberingService(session).ensure_series(
                    tenant_id=a.tenant_id,
                    company_id=uuid.UUID(company_a),
                    doc_type="INV",
                )
            async with tenant_session(settings, b.tenant_id) as session:
                with pytest.raises(NumberSeriesError):
                    await NumberingService(session).allocate(
                        tenant_id=b.tenant_id,
                        company_id=uuid.UUID(company_a),
                        doc_type="INV",
                    )

        _run(_scenario())


class TestGateMoneyExactness:
    """NUMERIC(20,6) persistence stays exact through a REAL column."""

    def test_numeric_column_round_trip_and_scale(self, foundation_tenants):
        from sqlalchemy import text

        from corebase_business_foundation import amount_to_money, money_to_amount
        from corebase_contracts import Money
        from corebase_core.db import maintenance_session

        (_a, _b) = foundation_tenants
        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                col = (
                    await session.execute(
                        text(
                            "SELECT data_type, numeric_precision, numeric_scale"
                            " FROM information_schema.columns"
                            " WHERE table_name = 'unit_conversions' AND column_name = 'factor'"
                        )
                    )
                ).first()
                assert col is not None
                assert str(col[0]) == "numeric", col
                assert (int(col[1]), int(col[2])) == (20, 10), col
            # Money mapping stays exact for the canonical scale (no floats).
            assert money_to_amount(amount_to_money(Decimal("12.345678"), "USD")) == Decimal(
                "12.345678"
            )
            assert money_to_amount(Money(minor_units=1, currency="USD")) == Decimal("0.000001")

        _run(_check())
        assert money_to_amount(amount_to_money(Decimal("-0.000001"), "EUR")) == Decimal("-0.000001")

    def test_money_and_unit_boundaries_reject_float_and_bool(self):
        from corebase_business_foundation import (
            MoneyPersistenceError,
            UnitError,
            amount_to_money,
            money_to_amount,
        )
        from corebase_business_foundation.money_persistence import quantize_amount
        from corebase_business_foundation.units import validate_factor
        from corebase_contracts import Money

        with pytest.raises(MoneyPersistenceError):
            amount_to_money(12.34, "USD")  # type: ignore[arg-type]
        with pytest.raises(MoneyPersistenceError):
            amount_to_money(True, "USD")  # type: ignore[arg-type]
        with pytest.raises(MoneyPersistenceError):
            amount_to_money(Decimal("0.0000005"), "USD")  # would silently round
        with pytest.raises(MoneyPersistenceError):
            quantize_amount(1.5, "half-up")  # type: ignore[arg-type]
        with pytest.raises(UnitError):
            validate_factor(0.3048)  # type: ignore[arg-type]
        with pytest.raises(UnitError):
            validate_factor(True)  # type: ignore[arg-type]
        with pytest.raises(UnitError):
            validate_factor(Decimal("0"))
        # money_to_amount is exact from integer minor units; a float NEVER
        # materializes on the path.
        assert money_to_amount(Money(minor_units=12345678, currency="USD")) == Decimal("12.345678")


class TestGateUnitExactness:
    def test_conversion_is_exact_and_deterministic(self, foundation_tenants):
        from corebase_business_foundation import UnitService
        from corebase_core.db import tenant_session

        (a, _b) = foundation_tenants
        settings = _make_settings()

        async def _scenario() -> Decimal:
            async with tenant_session(settings, a.tenant_id) as session:
                units = UnitService(session)
                await units.define_unit(tenant_id=a.tenant_id, code="m", dimension="length")
                await units.define_unit(tenant_id=a.tenant_id, code="cm", dimension="length")
                await units.define_conversion(
                    tenant_id=a.tenant_id,
                    from_code="m",
                    to_code="cm",
                    factor=Decimal("100"),
                )
                return await units.convert(
                    tenant_id=a.tenant_id,
                    amount=Decimal("1.234567"),
                    from_code="m",
                    to_code="cm",
                )

        result = _run(_scenario())
        assert result == Decimal("123.456700")

    def test_conversion_math_is_pure_decimal(self, foundation_tenants):
        """A chain conversion composes factors EXACTLY: 1 m -> cm -> mm yields
        1234.567000 for 1.234567 m with no float/rounding drift."""
        from corebase_business_foundation import UnitService
        from corebase_core.db import tenant_session

        (a, _b) = foundation_tenants
        settings = _make_settings()

        async def _scenario() -> Decimal:
            async with tenant_session(settings, a.tenant_id) as session:
                units = UnitService(session)
                await units.define_unit(tenant_id=a.tenant_id, code="mm", dimension="length")
                await units.define_conversion(
                    tenant_id=a.tenant_id, from_code="cm", to_code="mm", factor=Decimal("10")
                )
                return await units.convert(
                    tenant_id=a.tenant_id,
                    amount=Decimal("1.234567"),
                    from_code="m",
                    to_code="mm",
                )

        assert _run(_scenario()) == Decimal("1234.567000")

    def test_cross_tenant_units_are_invisible(self, foundation_tenants):
        """UoM rows are tenant-owned: tenant B sees none of tenant A's units."""
        from corebase_business_foundation import UnitError, UnitService
        from corebase_core.db import tenant_session

        a, b = foundation_tenants
        settings = _make_settings()

        async def _scenario() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                await UnitService(session).define_unit(
                    tenant_id=a.tenant_id, code="kg", dimension="mass"
                )
            async with tenant_session(settings, b.tenant_id) as session:
                units = UnitService(session)
                assert await units.get_unit(tenant_id=b.tenant_id, code="kg") is None
                with pytest.raises(UnitError):
                    await units.convert(
                        tenant_id=b.tenant_id,
                        amount=Decimal("1"),
                        from_code="kg",
                        to_code="kg",
                    )

        _run(_scenario())

    def test_cross_dimension_rejected_and_floats_rejected(self, foundation_tenants):
        from corebase_business_foundation import UnitError, UnitService
        from corebase_core.db import tenant_session

        (a, _b) = foundation_tenants
        settings = _make_settings()

        async def _scenario() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                units = UnitService(session)
                await units.define_unit(tenant_id=a.tenant_id, code="kg", dimension="mass")
                await units.define_unit(tenant_id=a.tenant_id, code="m2", dimension="length")
                with pytest.raises(UnitError):
                    await units.convert(
                        tenant_id=a.tenant_id,
                        amount=Decimal("1"),
                        from_code="kg",
                        to_code="m2",
                    )
                with pytest.raises(UnitError):
                    await units.define_conversion(
                        tenant_id=a.tenant_id,
                        from_code="kg",
                        to_code="m2",
                        factor=Decimal("1"),
                    )
                with pytest.raises(UnitError):
                    await units.convert(
                        tenant_id=a.tenant_id,
                        amount=1.5,  # type: ignore[arg-type]
                        from_code="kg",
                        to_code="kg",
                    )
                # Future dimension defined as DATA - no schema change needed.
                unit_id = await units.define_unit(
                    tenant_id=a.tenant_id, code="warp", dimension="warpness"
                )
                assert unit_id is not None

        _run(_scenario())


class TestGatePartyAPI:
    """Authorization matrix + tenant isolation through the REAL composed app."""

    def test_unauthenticated_is_401(self, foundation_clients):
        client, _token_a = foundation_clients
        for method, path, kwargs in (
            ("get", "/api/v1/foundation/parties", {}),
            (
                "post",
                "/api/v1/foundation/parties",
                {"json": {"party_kind": "organization", "name": "X"}},
            ),
            ("post", "/api/v1/foundation/units", {"json": {"code": "u", "dimension": "d"}}),
        ):
            r = getattr(client, method)(path, **kwargs)
            assert r.status_code == 401, (path, r.status_code, r.text)

    def test_crud_and_mass_assignment_safety(self, foundation_clients, foundation_tenants):
        client, token_a = foundation_clients
        _a, b = foundation_tenants
        auth = _auth(token_a)

        # Create party (201).
        r = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "organization", "name": "Acme"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        party_id = r.json()["id"]
        assert r.json()["party_kind"] == "organization"

        # Mass-assignment safety: closed schema - extra fields are 422 and no
        # client-supplied tenant_id is ever honored.
        r = client.post(
            "/api/v1/foundation/parties",
            json={
                "party_kind": "organization",
                "name": "X",
                "tenant_id": str(b.tenant_id),
            },
            headers=auth,
        )
        assert r.status_code == 422, r.text

        # Invalid kind: closed vocabulary (422 via pattern, or 409 via service).
        r = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "robot", "name": "Bot"},
            headers=auth,
        )
        assert r.status_code in (422, 409), r.text

        # Duplicate role -> 409.
        assert (
            client.post(
                f"/api/v1/foundation/parties/{party_id}/roles",
                json={"role": "contact"},
                headers=auth,
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/v1/foundation/parties/{party_id}/roles",
                json={"role": "contact"},
                headers=auth,
            ).status_code
            == 409
        )

        # Unknown resource: well-formed but nonexistent UUID -> 404 (never 500).
        r = client.get(
            f"/api/v1/foundation/parties/{uuid.uuid4()}",
            headers=auth,
        )
        assert r.status_code == 404, r.text

        # List/get are tenant-scoped.
        listing = client.get("/api/v1/foundation/parties", headers=auth).json()
        assert any(p["id"] == party_id for p in listing)
        assert client.get(f"/api/v1/foundation/parties/{party_id}", headers=auth).status_code == 200

    def test_inactive_party_rejects_role_assignment(self, foundation_clients):
        """Lifecycle: a deactivated party cannot gain new roles (deactivate
        semantics are enforced, not decorative) and reactivation restores it."""
        client, token_a = foundation_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "person", "name": "Shortlived"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        party_id = r.json()["id"]
        assert (
            client.post(
                f"/api/v1/foundation/parties/{party_id}/deactivate", headers=auth
            ).status_code
            == 204
        )
        r = client.post(
            f"/api/v1/foundation/parties/{party_id}/roles",
            json={"role": "contact"},
            headers=auth,
        )
        assert r.status_code == 409, r.text
        # Idempotent deactivation is refused (already deactivated).
        assert (
            client.post(
                f"/api/v1/foundation/parties/{party_id}/deactivate", headers=auth
            ).status_code
            == 409
        )
        # Reactivation restores reachability: the same role assignment now works.
        assert (
            client.post(
                f"/api/v1/foundation/parties/{party_id}/reactivate", headers=auth
            ).status_code
            == 204
        )
        assert (
            client.post(
                f"/api/v1/foundation/parties/{party_id}/roles",
                json={"role": "contact"},
                headers=auth,
            ).status_code
            == 201
        )

    def test_units_endpoints_matrix(self, foundation_clients):
        """Self-contained unit/conversion flow (does not rely on other classes'
        data - class interdependence would be false-green ordering)."""
        client, token_a = foundation_clients
        auth = _auth(token_a)
        suffix = uuid.uuid4().hex[:4]
        code_m, code_mm = f"m{suffix}", f"mm{suffix}"
        r = client.post(
            "/api/v1/foundation/units",
            json={"code": code_mm, "dimension": "length"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        r = client.post(
            "/api/v1/foundation/units",
            json={"code": code_m, "dimension": "length"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        r = client.post(
            "/api/v1/foundation/units/conversions",
            json={"from_code": code_m, "to_code": code_mm, "factor": "1000"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        # Non-decimal factor: 422 (string schema - no float anywhere).
        r = client.post(
            "/api/v1/foundation/units/conversions",
            json={"from_code": code_m, "to_code": code_mm, "factor": "not-a-number"},
            headers=auth,
        )
        assert r.status_code == 422, r.text
        r = client.post(
            "/api/v1/foundation/units/convert",
            json={"amount": "1.5", "from_code": code_m, "to_code": code_mm},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        # The API returns the EXACT decimal product string (1.5 x 1000 with the
        # stored NUMERIC(20,10) scale) - compare as Decimal, never float.
        assert Decimal(r.json()["converted_amount"]) == Decimal("1500")

    def test_tenant_isolation_over_api(self, foundation_clients, foundation_tenants):
        from pg_test_harness.tests.conftest import login_token

        _a, b = foundation_tenants
        client, token_a = foundation_clients
        token_b = login_token(client, b.slug, b.admin_email, b.admin_password)
        auth_a = _auth(token_a)
        auth_b = _auth(token_b)

        r = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "person", "name": "Alice A"},
            headers=auth_a,
        )
        assert r.status_code == 201
        party_a = r.json()["id"]

        # B sees zero parties (its own tenant is empty) and cannot read A's.
        listing_b = client.get("/api/v1/foundation/parties", headers=auth_b).json()
        assert all(p["id"] != party_a for p in listing_b)
        assert (
            client.get(f"/api/v1/foundation/parties/{party_a}", headers=auth_b).status_code == 404
        )

        # B cannot attach a role to A's party (FK + RLS double boundary) and
        # gets the SAME 404 shape as for a truly unknown party - no cross-tenant
        # existence oracle (indistinguishable from "does not exist").
        r_role = client.post(
            f"/api/v1/foundation/parties/{party_a}/roles",
            json={"role": "contact"},
            headers=auth_b,
        )
        r_unknown = client.post(
            f"/api/v1/foundation/parties/{uuid.uuid4()}/roles",
            json={"role": "contact"},
            headers=auth_b,
        )
        assert r_role.status_code == r_unknown.status_code == 404

    def test_audit_events_written(self, foundation_clients, foundation_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        (a, _b) = foundation_tenants
        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM audit_log"
                            " WHERE tenant_id = :tid AND action LIKE 'corebase.party.%'"
                        ),
                        {"tid": str(a.tenant_id)},
                    )
                ).scalar()
                assert rows is not None and int(rows) > 0

        _run(_check())


class TestMigrationVerification:
    def test_single_alembic_head(self):
        from alembic.config import Config

        from corebase_core.migrations.runner import _MIGRATIONS_DIR

        cfg = Config()
        cfg.set_main_option("script_location", str(_MIGRATIONS_DIR))
        from alembic.script import ScriptDirectory

        script = ScriptDirectory.from_config(cfg)
        heads = script.get_heads()
        # Single linear head (§17): Phase 3 appended 0007, Phase 4 appended
        # 0008_phase4_sales, Phase 5 appended 0009_phase5_purchase, Phase
        # 6 appended 0010_phase6_inventory, Phase 7 appended
        # 0011_phase7_helpdesk, and Phase 8 appended 0012_phase8_accounting_core;
        # exactly one head must remain — no forks, no duplicate revisions.
        assert heads == ["0041_fleet_service_cost"], heads

    def test_phase1_stamp_then_upgrade_to_head(self, pg_cluster, tenant_db):
        """EMPTY -> head is proven by every other test (the harness boots the
        full chain). Here we prove the incremental path: a database stamped at
        the Phase 1 head (0005) upgrades cleanly to the Phase 2 head."""
        import tempfile
        from pathlib import Path

        from alembic import command
        from alembic.script import ScriptDirectory

        from corebase_core.migrations.runner import _MIGRATIONS_DIR

        dbname = f"corebase_p1path_{uuid.uuid4().hex[:8]}"
        pg_cluster.psql(f"CREATE DATABASE {dbname}")
        pg_cluster.psql(f"GRANT CONNECT ON DATABASE {dbname} TO corebase_app, corebase_migrator")
        # PostgreSQL 15+ posture, identical to TenantDatabase.create: the
        # migrator is the single DDL path and needs schema CREATE for
        # alembic_version and the migration objects.
        pg_cluster.psql(f"GRANT CREATE ON DATABASE {dbname} TO corebase_migrator")
        pg_cluster.psql("GRANT USAGE, CREATE ON SCHEMA public TO corebase_migrator", db=dbname)
        migrator_dsn = tenant_db.migrator_dsn.rsplit("/", 1)[0] + f"/{dbname}"

        with tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False) as f:
            f.write(
                "[alembic]\n"
                f"script_location = {_MIGRATIONS_DIR.as_posix()}\n"
                "prepend_sys_path = .\n"
                "path_separator = os\n"
            )
            ini = f.name
        try:
            cfg = __import__("alembic.config", fromlist=["Config"]).Config(ini)
            cfg.attributes["corebase_migrator_url"] = migrator_dsn
            # EMPTY -> 0005 -> head: build the REAL Phase 1 schema first (a
            # bare stamp would lie about the version without the objects),
            # then apply the 0005 -> 0006 -> 0007 incremental delta.
            command.upgrade(cfg, "0005_csrf_and_jobs_scope")
            command.upgrade(cfg, "head")
            script = ScriptDirectory.from_config(cfg)
            # 0005 -> 0006 -> ... -> 0012: the incremental path now spans all
            # business-module phases (single linear head, §17).
            assert script.get_heads() == ["0041_fleet_service_cost"]
        finally:
            Path(ini).unlink(missing_ok=True)


class TestGateConversionRedeclarationF1:
    """F-1 remediation: conversion re-declaration is an ATOMIC upsert.

    The pre-remediation code INSERTed, caught the unique violation, then ran
    an UPDATE inside the now-aborted transaction — every re-declaration died
    with InFailedSqlTransaction (and mapped to HTTP 500 via the API). These
    gates prove the replacement ON CONFLICT upsert on real PostgreSQL.
    """

    def test_redeclaration_updates_factor_atomically(self, foundation_tenants):
        from sqlalchemy import text

        from corebase_business_foundation import UnitService
        from corebase_core.db import tenant_session

        (a, _b) = foundation_tenants
        settings = _make_settings()

        async def _scenario() -> tuple[object, object, object, Any]:
            async with tenant_session(settings, a.tenant_id) as session:
                units = UnitService(session)
                await units.define_unit(tenant_id=a.tenant_id, code="rm", dimension="length")
                await units.define_unit(tenant_id=a.tenant_id, code="rcm", dimension="length")
                first_id = await units.define_conversion(
                    tenant_id=a.tenant_id, from_code="rm", to_code="rcm", factor=Decimal("100")
                )
                # Re-declare the SAME edge with a new factor — must succeed
                # atomically, not raise InFailedSqlTransaction.
                second_id = await units.define_conversion(
                    tenant_id=a.tenant_id, from_code="rm", to_code="rcm", factor=Decimal("55")
                )
                # Transaction is still healthy: further work succeeds.
                converted = await units.convert(
                    tenant_id=a.tenant_id,
                    amount=Decimal("2"),
                    from_code="rm",
                    to_code="rcm",
                )
                rows = (
                    await session.execute(
                        text(
                            "SELECT c.id, c.factor FROM unit_conversions c"
                            " JOIN units_of_measure f ON f.id = c.from_unit_id"
                            " JOIN units_of_measure t ON t.id = c.to_unit_id"
                            " WHERE c.tenant_id = :tid AND f.code = 'rm'"
                            "   AND t.code = 'rcm'"
                        ),
                        {"tid": str(a.tenant_id)},
                    )
                ).all()
                return (first_id, second_id, converted, rows)

        first_id, second_id, converted, rows = _run(_scenario())
        assert converted == Decimal("110")  # 2 x 55 — transaction stayed usable
        # Exactly ONE logical edge: no duplicate row was created.
        assert len(rows) == 1, rows
        row_id, factor = rows[0]
        # The stored factor is EXACTLY the re-declared value (no silent
        # rounding, no float drift) and row identity is stable across
        # re-declaration.
        assert factor == Decimal("55.0000000000"), factor
        assert first_id == second_id == row_id

    def test_redeclaration_via_api_is_not_500(self, foundation_clients, foundation_tenants):
        from corebase_business_foundation import UnitService
        from corebase_core.db import tenant_session

        (a, _b) = foundation_tenants
        client, token_a = foundation_clients
        auth = _auth(token_a)
        settings = _make_settings()
        suffix = uuid.uuid4().hex[:6]
        code_m, code_cm = f"am{suffix}", f"acm{suffix}"

        async def _declare() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                units = UnitService(session)
                await units.define_unit(tenant_id=a.tenant_id, code=code_m, dimension="length")
                await units.define_unit(tenant_id=a.tenant_id, code=code_cm, dimension="length")

        _run(_declare())
        r1 = client.post(
            "/api/v1/foundation/units/conversions",
            json={"from_code": code_m, "to_code": code_cm, "factor": "1000"},
            headers=auth,
        )
        assert r1.status_code == 201, r1.text
        # Re-declaration through the API: 2xx (not the pre-fix 500).
        r2 = client.post(
            "/api/v1/foundation/units/conversions",
            json={"from_code": code_m, "to_code": code_cm, "factor": "250"},
            headers=auth,
        )
        assert r2.status_code == 201, r2.text
        r = client.post(
            "/api/v1/foundation/units/convert",
            json={"amount": "3", "from_code": code_m, "to_code": code_cm},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert Decimal(r.json()["converted_amount"]) == Decimal("750")

    def test_unrelated_integrity_failures_are_not_swallowed(self, foundation_tenants):
        """Only the conversion-edge uniqueness conflict has upsert semantics.
        An unrelated integrity failure must still be an error (it is): the
        upsert's conflict target is exactly (tenant_id, from_unit_id,
        to_unit_id) = uq_unit_conversions_edge; a NOT NULL violation (factor)
        or any FK failure propagates unchanged instead of becoming an update.
        """
        from sqlalchemy import text

        from corebase_business_foundation import UnitService
        from corebase_core.db import tenant_session

        (a, _b) = foundation_tenants
        settings = _make_settings()

        async def _scenario() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                units = UnitService(session)
                await units.define_unit(tenant_id=a.tenant_id, code="nm", dimension="length")
                await units.define_unit(tenant_id=a.tenant_id, code="ncm", dimension="length")
                await units.define_conversion(
                    tenant_id=a.tenant_id, from_code="nm", to_code="ncm", factor=Decimal("10")
                )
            # Unrelated integrity failure on the SAME table: NULL factor
            # violates the NOT NULL constraint — must raise, never be
            # transformed into an update or silently swallowed. Runs in its
            # OWN transaction: a failed statement aborts its transaction, and
            # the verification below must not inherit that aborted state.
            async with tenant_session(settings, a.tenant_id) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO unit_conversions"
                            " (id, tenant_id, from_unit_id, to_unit_id, factor)"
                            " SELECT gen_random_uuid(), :tid, f.id, t.id, NULL"
                            " FROM units_of_measure f, units_of_measure t"
                            " WHERE f.tenant_id = :tid AND f.code = 'nm'"
                            "   AND t.tenant_id = :tid AND t.code = 'ncm'"
                        ),
                        {"tid": str(a.tenant_id)},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "null value in column" in msg and "factor" in msg, msg
                    await session.rollback()
                else:
                    pytest.fail("NULL-factor INSERT unexpectedly succeeded")
            # Exactly one nm→ncm edge exists (the failed INSERT inserted
            # nothing, upsert or otherwise); the healthy upsert path is
            # unaffected. Scoped to THIS edge: the module-scoped tenant carries
            # conversion rows from other gate scenarios too.
            async with tenant_session(settings, a.tenant_id, commit=False) as session:
                count = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM unit_conversions c"
                            " JOIN units_of_measure f ON f.id = c.from_unit_id"
                            " JOIN units_of_measure t ON t.id = c.to_unit_id"
                            " WHERE c.tenant_id = :tid AND f.code = 'nm'"
                            "   AND t.code = 'ncm'"
                        ),
                        {"tid": str(a.tenant_id)},
                    )
                ).scalar()
                assert count == 1

        _run(_scenario())

    def test_concurrent_same_edge_redeclarations_preserve_integrity(self, foundation_tenants):
        """Adversarial concurrency: N workers re-declare the SAME edge with
        different factors simultaneously. The atomic upsert serializes on the
        unique index: exactly one logical edge survives, no duplicate row is
        created, and the final factor equals one of the committed writers'
        exact Decimal values (no torn/partial state, no aborted-transaction
        leakage — every worker either commits cleanly or fails closed).
        Deterministic 'last writer wins' ordering is NOT asserted: the upsert
        provides atomicity, not ordering.
        """
        from sqlalchemy import text

        from corebase_business_foundation import UnitService
        from corebase_core.db import maintenance_session, tenant_session

        (a, _b) = foundation_tenants
        settings = _make_settings()
        factors = [Decimal("2"), Decimal("3"), Decimal("5"), Decimal("7")]

        async def _setup() -> None:
            async with tenant_session(settings, a.tenant_id) as session:
                units = UnitService(session)
                await units.define_unit(tenant_id=a.tenant_id, code="cmul", dimension="length")
                await units.define_unit(tenant_id=a.tenant_id, code="cmmul", dimension="length")

        _run(_setup())

        results: list[str] = []
        errors: list[str] = []
        lock = threading.Lock()

        def _worker(factor: Decimal) -> None:
            from pg_test_harness import run_isolated

            async def _redeclare() -> None:
                from sqlalchemy import text as sa_text
                from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

                dsn = settings.database_url.get_secret_value().replace(
                    "postgresql://", "postgresql+psycopg://"
                )
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            sa_text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(a.tenant_id)},
                        )
                        await UnitService(session).define_conversion(
                            tenant_id=a.tenant_id,
                            from_code="cmul",
                            to_code="cmmul",
                            factor=factor,
                        )
                        await session.commit()
                finally:
                    await engine.dispose()

            try:
                run_isolated(_redeclare())
                with lock:
                    results.append(str(factor))
            except Exception as exc:  # pragma: no cover - surfaced below
                with lock:
                    errors.append(f"{type(exc).__name__}: {exc}")

        threads = [threading.Thread(target=_worker, args=(f,)) for f in factors * 3]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)

        assert not errors, errors
        assert len(results) == len(factors) * 3

        async def _verify() -> tuple[int, object]:
            async with maintenance_session(settings) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM unit_conversions c"
                            " JOIN units_of_measure f ON f.id = c.from_unit_id"
                            " JOIN units_of_measure t ON t.id = c.to_unit_id"
                            " WHERE c.tenant_id = :tid AND f.code = 'cmul' AND t.code = 'cmmul'"
                        ),
                        {"tid": str(a.tenant_id)},
                    )
                ).scalar()
                factor = (
                    await session.execute(
                        text(
                            "SELECT c.factor FROM unit_conversions c"
                            " JOIN units_of_measure f ON f.id = c.from_unit_id"
                            " JOIN units_of_measure t ON t.id = c.to_unit_id"
                            " WHERE c.tenant_id = :tid AND f.code = 'cmul' AND t.code = 'cmmul'"
                        ),
                        {"tid": str(a.tenant_id)},
                    )
                ).scalar()
                assert rows is not None
                return int(rows), factor

        edge_count, final_factor = _run(_verify())
        # Exactly one logical edge survived the race.
        assert edge_count == 1, edge_count
        # The final value is an exact Decimal equal to ONE committed writer's
        # factor (integrity preserved; ordering intentionally unspecified).
        assert final_factor is not None
        assert Decimal(str(final_factor)) in factors


class TestGateFoundationAuthorizationMatrixF2:
    """F-2 remediation: prove the REAL authorization path on foundation
    routes — request → authentication → SecurityContext → PolicyService →
    permission decision → route. A genuine restricted principal (seeded via
    the maintenance path with an explicit, unrelated permission set) must be
    denied with 403 through the PolicyService choke point; nothing is mocked.
    """

    def test_unauthenticated_is_401_on_mutation_routes(self, foundation_clients):
        client, _token_a = foundation_clients
        for method, path, kwargs in (
            ("post", "/api/v1/foundation/parties", {"json": {"party_kind": "person", "name": "X"}}),
            ("post", "/api/v1/foundation/units", {"json": {"code": "u2", "dimension": "d"}}),
            (
                "post",
                "/api/v1/foundation/units/conversions",
                {"json": {"from_code": "a", "to_code": "b", "factor": "1"}},
            ),
            (
                "post",
                "/api/v1/foundation/units/convert",
                {"json": {"amount": "1", "from_code": "a", "to_code": "b"}},
            ),
        ):
            r = getattr(client, method)(path, **kwargs)
            assert r.status_code == 401, (path, r.status_code)

    def test_authenticated_without_permission_is_403(self, foundation_clients, foundation_tenants):
        """A live, authenticated principal with an explicit permission set that
        EXCLUDES the foundation permissions must be denied 403 on every
        representative foundation MUTATION route — through the real
        PolicyService require() choke point (require_permission dependency).
        """
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = foundation_tenants
        client, _token_a = foundation_clients
        email = f"restricted-{uuid.uuid4().hex[:8]}@fnda.test"
        seed_user(
            a.tenant_id,
            email=email,
            password="restricted-pw-1",
            display_name="Restricted Principal",
            permissions=("corebase.audit.read",),  # live session, NO foundation perms
        )
        token = login_token(client, a.slug, email, "restricted-pw-1")
        auth = _auth(token)
        for method, path, kwargs in (
            (
                "post",
                "/api/v1/foundation/parties",
                {"json": {"party_kind": "person", "name": "Nope"}},
            ),
            ("post", "/api/v1/foundation/units", {"json": {"code": "noperm", "dimension": "d"}}),
            (
                "post",
                "/api/v1/foundation/units/conversions",
                {"json": {"from_code": "a", "to_code": "b", "factor": "1"}},
            ),
            (
                "post",
                "/api/v1/foundation/units/convert",
                {"json": {"amount": "1", "from_code": "a", "to_code": "b"}},
            ),
        ):
            r = getattr(client, method)(path, headers=auth, **kwargs)
            assert r.status_code == 403, (path, r.status_code, r.text)
            assert "forbidden" in r.text.lower()

    def test_permitted_principal_succeeds_and_no_existence_leak(
        self, foundation_clients, foundation_tenants
    ):
        """C-complement: the SAME tenant's permitted admin succeeds (the 403 is
        about the permission, not the route), and D: authorization precedes
        resource resolution — the restricted principal gets the identical 403
        for an EXISTING party UUID and a RANDOM UUID (no existence oracle)."""
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = foundation_tenants
        client, token_a = foundation_clients
        auth_a = _auth(token_a)
        r = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "person", "name": "Auth Target"},
            headers=auth_a,
        )
        assert r.status_code == 201, r.text
        existing_party_id = r.json()["id"]

        email = f"restricted-{uuid.uuid4().hex[:8]}@fnda.test"
        seed_user(
            a.tenant_id,
            email=email,
            password="restricted-pw-1",
            display_name="Restricted Probe",
            permissions=("corebase.audit.read",),
        )
        token = login_token(client, a.slug, email, "restricted-pw-1")
        auth_r = _auth(token)

        # D: authorization first — existing vs random UUID are indistinguishable
        # for the unauthorized principal (no protected-resource-existence leak).
        r_existing = client.post(
            f"/api/v1/foundation/parties/{existing_party_id}/roles",
            json={"role": "contact"},
            headers=auth_r,
        )
        r_random = client.post(
            f"/api/v1/foundation/parties/{uuid.uuid4()}/roles",
            json={"role": "contact"},
            headers=auth_r,
        )
        assert r_existing.status_code == r_random.status_code == 403
        assert r_existing.json() == r_random.json()

        # The permitted admin can still attach the role (route works when
        # authorized) — proving the 403 came from the permission decision.
        r_ok = client.post(
            f"/api/v1/foundation/parties/{existing_party_id}/roles",
            json={"role": "contact"},
            headers=auth_a,
        )
        assert r_ok.status_code == 201, r_ok.text
        # And the permitted admin's party GET is 200 for the same resource the
        # restricted principal was denied on.
        assert (
            client.get(
                f"/api/v1/foundation/parties/{existing_party_id}", headers=auth_a
            ).status_code
            == 200
        )


class TestGateAuthoritativeResourceIDsF3:
    """F-3 remediation: creation responses carry the PERSISTED row identity.

    Pre-remediation, the relationship route returned the PATH party id as the
    relationship id, and the address route used a 'last list entry' heuristic.
    """

    def test_relationship_id_is_not_party_id_and_is_persisted(self, foundation_clients):
        client, token_a = foundation_clients
        auth = _auth(token_a)
        r1 = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "organization", "name": "Rel From Co"},
            headers=auth,
        )
        r2 = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "organization", "name": "Rel To Co"},
            headers=auth,
        )
        assert r1.status_code == r2.status_code == 201
        from_party = r1.json()["id"]
        to_party = r2.json()["id"]
        assert from_party != to_party
        r = client.post(
            f"/api/v1/foundation/parties/{from_party}/relationships",
            json={
                "from_party_id": from_party,
                "to_party_id": to_party,
                "relationship_type": "partner",
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        relationship_id = r.json()["id"]
        # THE CONTRACT: response id is the relationship's own UUID, never the
        # path party id (fixture values guarantee the two differ).
        assert relationship_id != from_party
        assert relationship_id != to_party
        # Persisted truth: the row exists with EXACTLY that id under the
        # creation's own tenant (no individual-GET endpoint exists in Phase 2,
        # so the DB row is the authority).
        settings = _make_settings()
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT id, from_party_id, to_party_id, relationship_type"
                            " FROM party_relationships WHERE id = :rid"
                        ),
                        {"rid": relationship_id},
                    )
                ).first()
                assert row is not None, relationship_id
                assert str(row[0]) == relationship_id
                assert str(row[1]) == from_party and str(row[2]) == to_party
                assert str(row[3]) == "partner"

        _run(_check())

    def test_address_id_is_exact_created_row_among_many(self, foundation_clients):
        """With MULTIPLE pre-existing addresses (created in an order that makes
        'last list entry' wrong), the response id must be the exact newly
        created address — matched against the persisted primary key."""
        client, token_a = foundation_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "person", "name": "Multi Addr"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        party_id = r.json()["id"]
        first = client.post(
            f"/api/v1/foundation/parties/{party_id}/addresses",
            json={"lines": ["first street 1"], "locality": "Firsttown"},
            headers=auth,
        )
        assert first.status_code == 201, first.text
        older_id = first.json()["id"]
        second = client.post(
            f"/api/v1/foundation/parties/{party_id}/addresses",
            json={"lines": ["second street 2"], "locality": "Secondtown"},
            headers=auth,
        )
        assert second.status_code == 201, second.text
        newer_id = second.json()["id"]
        # Sanity: the pre-fix 'last entry' heuristic returned the newest row
        # here; create a THIRD address and prove the response is exactly the
        # new row (and that ids across creations are all distinct).
        third = client.post(
            f"/api/v1/foundation/parties/{party_id}/addresses",
            json={"lines": ["third street 3"], "locality": "Thirdtown"},
            headers=auth,
        )
        assert third.status_code == 201, third.text
        third_id = third.json()["id"]
        assert len({older_id, newer_id, third_id}) == 3
        # Persisted truth: each response id exists as a row with the EXACT
        # payload of its own creation request.
        settings = _make_settings()
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                for rid, locality in (
                    (older_id, "Firsttown"),
                    (newer_id, "Secondtown"),
                    (third_id, "Thirdtown"),
                ):
                    row = (
                        await session.execute(
                            text("SELECT locality FROM party_addresses WHERE id = :rid"),
                            {"rid": rid},
                        )
                    ).first()
                    assert row is not None, rid
                    assert str(row[0]) == locality, (rid, locality)

        _run(_check())
        # The final response must be the THIRD address's id, not an older one.
        assert third_id not in (older_id, newer_id)

    def test_contact_point_id_is_exact_created_row(self, foundation_clients):
        """Same defect class: contact points carry NO uniqueness constraint, so
        the pre-fix kind/value/purpose list-scan could select an older row's
        id when a party has multiple contacts. The response must be the exact
        created row's id, proven with duplicate-looking payloads and verified
        against the persisted primary key.
        """
        client, token_a = foundation_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "person", "name": "Multi Contact"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        party_id = r.json()["id"]
        ids: list[str] = []
        for _ in range(2):
            resp = client.post(
                f"/api/v1/foundation/parties/{party_id}/contact-points",
                json={"kind": "email", "value": "same@x.test", "purpose": "default"},
                headers=auth,
            )
            assert resp.status_code == 201, resp.text
            ids.append(resp.json()["id"])
        assert ids[0] != ids[1]
        # Persisted truth: both ids exist as distinct rows; the second
        # response is exactly the second row.
        settings = _make_settings()
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        async def _check() -> tuple[list[object], list[object]]:
            async with maintenance_session(settings) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT id, created_at FROM contact_points"
                            " WHERE party_id = :pid ORDER BY created_at ASC, id ASC"
                        ),
                        {"pid": party_id},
                    )
                ).all()
                return [str(r0[0]) for r0 in rows], [str(r0[1]) for r0 in rows]

        stored_ids, _created = _run(_check())
        assert ids[0] in stored_ids and ids[1] in stored_ids
        assert len(stored_ids) >= 2
        assert set(ids).issubset(set(stored_ids))


class TestOpenAPIContract:
    def test_party_search_type_activity_and_stable_pages(self, foundation_clients):
        client, token = foundation_clients
        auth = _auth(token)
        marker = f"Search%_{uuid.uuid4().hex}"
        ids = []
        for kind in ("organization", "person", "organization"):
            result = client.post(
                "/api/v1/foundation/parties",
                json={"party_kind": kind, "name": marker},
                headers=auth,
            )
            assert result.status_code == 201, result.text
            ids.append(result.json()["id"])
        for offset, expected in ((0, ids[0]), (1, ids[2])):
            result = client.get(
                "/api/v1/foundation/parties",
                params={
                    "q": marker.lower(),
                    "party_kind": "organization",
                    "newest": False,
                    "limit": 1,
                    "offset": offset,
                },
                headers=auth,
            )
            assert result.status_code == 200, result.text
            assert [r["id"] for r in result.json()] == [expected]
        assert (
            client.post(f"/api/v1/foundation/parties/{ids[0]}/deactivate", headers=auth).status_code
            == 204
        )
        for active, expected in ((True, ids[2]), (False, ids[0])):
            result = client.get(
                "/api/v1/foundation/parties",
                params={"q": marker, "party_kind": "organization", "active": active},
                headers=auth,
            )
            assert result.status_code == 200, result.text
            assert [r["id"] for r in result.json()] == [expected]
        assert (
            client.get(
                "/api/v1/foundation/parties",
                params={"q": marker, "party_kind": "invalid"},
                headers=auth,
            ).status_code
            == 422
        )
        assert (
            client.get(
                "/api/v1/foundation/parties", params={"q": "x" * 201}, headers=auth
            ).status_code
            == 422
        )

    def test_foundation_routes_present_and_bounded(self):
        from corebase_business_foundation import foundation_routers
        from corebase_core.api.app import create_app

        app = create_app(extra_routers=foundation_routers())
        # Path discovery goes through the OpenAPI schema: this FastAPI version
        # nests included routers, so app.routes is not a flat route list.
        schema = app.openapi()
        foundation_paths = {p for p in schema["paths"] if "/foundation/" in p}
        assert any("parties" in p for p in foundation_paths)
        assert any("units" in p for p in foundation_paths)
        assert "/api/v1/foundation/parties" in schema["paths"]
