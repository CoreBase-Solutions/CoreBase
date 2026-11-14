"""Phase 1 real-PostgreSQL integration & security tests.

These are THE exit-gate suites (master directive §6):
- test_rls_isolation.py — EXIT GATE 1: cross-tenant RLS attack suite
  (real PostgreSQL, real migrations, real roles — nothing mocked);
- test_module_lifecycle.py — EXIT GATE 2: reference module
  install/enable/disable + explicit permission consent end-to-end;
- test_approvals_api.py — EXIT GATE 3: approvals primitive through the API.

Skipped cleanly when the ``postgresql-binaries`` wheel is unavailable; when it
IS available, every test here runs against a genuine PostgreSQL server process
booted from the REAL Alembic migration chain. Nothing is mocked, no SQLite, no
SQL-string inspection.
"""

from __future__ import annotations

import uuid

import pytest

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)


# Fixtures: the SHARED conftest fixtures (pg_cluster / tenant_db / tenants /
# api_env) are used directly — this module deliberately does not shadow them.
# Shadowing previously booted a SECOND ephemeral cluster whose migration run
# resolved its DSN through the same cached settings as the first (pre-fix),
# and forces RLS suites to run against a different database than the API
# suites; a single shared cluster keeps all gate evidence on one real DB.


class TestGate1CrossTenantIsolation:
    """EXIT GATE 1 — REAL PostgreSQL cross-tenant attack suite (§5)."""

    def test_tenant_a_sees_only_own_rows(self, tenant_db, tenants):
        from sqlalchemy import text

        from corebase_core.db import tenant_session
        from corebase_core.settings import Settings

        a, _b = tenants
        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
            # Tenant A inserts an organization inside its own context.
            async with tenant_session(settings, a) as session:
                await session.execute(
                    text(
                        "INSERT INTO organizations (id, tenant_id, name) VALUES (:id, :tid, :name)"
                    ),
                    {"id": str(uuid.uuid4()), "tid": str(a), "name": "A Org"},
                )
            # A fresh context sees exactly its own rows — never B's.
            async with tenant_session(settings, a, commit=False) as session:
                rows = (await session.execute(text("SELECT tenant_id FROM organizations"))).all()
                assert rows, "tenant A must see its own permitted data"
                assert {str(r[0]) for r in rows} == {str(a)}
            # The maintenance path proves both tenants' rows exist server-side.
            from corebase_core.db import maintenance_session

            async with maintenance_session(settings) as session:
                counts = (
                    await session.execute(
                        text("SELECT tenant_id, COUNT(*) FROM organizations GROUP BY tenant_id")
                    )
                ).all()
                by_tenant = {str(r[0]): int(r[1]) for r in counts}
                assert by_tenant.get(str(a)) == 1, by_tenant
                assert set(by_tenant) <= {str(a), str(_b)}, by_tenant

        from pg_test_harness import run

        run(_scenario())

    def test_tenant_a_cannot_update_tenant_b_rows(self, tenant_db, tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session, tenant_session
        from corebase_core.settings import Settings

        a, b = tenants
        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )
        org_id = str(uuid.uuid4())

        async def _scenario() -> None:
            # Seed B's organization through the only legitimate privileged path.
            async with maintenance_session(settings) as session:
                await session.execute(
                    text(
                        "INSERT INTO organizations (id, tenant_id, name) VALUES (:id, :tid, :name)"
                    ),
                    {"id": org_id, "tid": str(b), "name": "B Org"},
                )
            # A attacks: attempt UPDATE on B's row under A's context.
            async with tenant_session(settings, a) as session:
                result = await session.execute(
                    text("UPDATE organizations SET name = 'HACKED' WHERE id = :oid"),
                    {"oid": org_id},
                )
                assert result.rowcount == 0, "tenant A must not update tenant B data"  # type: ignore[attr-defined]  # rowcount is psycopg-accurate here
            # A attempts DELETE on B's row.
            async with tenant_session(settings, a) as session:
                result = await session.execute(
                    text("DELETE FROM organizations WHERE id = :oid"),
                    {"oid": org_id},
                )
                assert result.rowcount == 0, "tenant A must not delete tenant B data"  # type: ignore[attr-defined]  # rowcount is psycopg-accurate here
            # B still sees its untouched row.
            async with tenant_session(settings, b, commit=False) as session:
                row = (
                    await session.execute(
                        text("SELECT name FROM organizations WHERE id = :oid"),
                        {"oid": org_id},
                    )
                ).first()
                assert row is not None and row[0] == "B Org"

        from pg_test_harness import run

        run(_scenario())

    def test_tenant_a_cannot_insert_rows_owned_by_tenant_b(self, tenant_db, tenants):
        from sqlalchemy import text

        from corebase_core.db import tenant_session
        from corebase_core.settings import Settings

        a, b = tenants
        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
            async with tenant_session(settings, a) as session:
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text(
                            "INSERT INTO organizations (id, tenant_id, name)"
                            " VALUES (:id, :tid, :name)"
                        ),
                        {"id": str(uuid.uuid4()), "tid": str(b), "name": "smuggled"},
                    )
                # WITH CHECK violation — the RLS write guard fired.
                assert "row-level security" in str(excinfo.value).lower()

        from pg_test_harness import run

        run(_scenario())

    def test_missing_tenant_context_fails_closed(self, tenant_db):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory
        from corebase_core.settings import Settings

        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
            factory = get_session_factory(settings)
            async with factory() as session:
                rows = (await session.execute(text("SELECT COUNT(*) FROM users"))).first()
                assert rows is not None and int(rows[0]) == 0, (
                    "missing tenant context must return zero rows (fail closed)"
                )
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text(
                            "INSERT INTO organizations (id, tenant_id, name)"
                            " VALUES (:id, :tid, :name)"
                        ),
                        {"id": str(uuid.uuid4()), "tid": str(uuid.uuid4()), "name": "no ctx"},
                    )
                assert "row-level security" in str(excinfo.value).lower()

        from pg_test_harness import run

        run(_scenario())

    def test_invalid_and_forged_tenant_context_fail_safely(self, tenant_db):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory
        from corebase_core.settings import Settings

        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
            factory = get_session_factory(settings)
            # Garbage value: the server-side cast either errors (fail closed)
            # or yields NULL — either way, ZERO rows may be returned.
            async with factory() as session:
                await session.execute(
                    text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                    {"tid": "not-a-uuid"},
                )
                try:
                    rows = (await session.execute(text("SELECT COUNT(*) FROM users"))).first()
                    assert rows is not None and int(rows[0]) == 0
                except Exception as exc:
                    assert "invalid input syntax" in str(exc).lower(), exc
            # A syntactically valid UUID that does not exist → zero rows.
            async with factory() as session:
                await session.execute(
                    text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                    {"tid": str(uuid.uuid4())},
                )
                rows = (await session.execute(text("SELECT COUNT(*) FROM users"))).first()
                assert rows is not None and int(rows[0]) == 0

        from pg_test_harness import run

        run(_scenario())

    def test_runtime_role_cannot_bypass_rls(self, tenant_db, tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory
        from corebase_core.settings import Settings

        _a, _b = tenants
        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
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
            # Even with the exact tenant id KNOWN, a direct bypass attempt
            # cannot disable RLS — the runtime role is not the table owner
            # (ALTER TABLE ... RLS requires ownership).
            async with factory() as session:
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text("ALTER TABLE organizations DISABLE ROW LEVEL SECURITY")
                    )
                message = str(excinfo.value).lower()
                assert "permission denied" in message or "must be owner" in message, message

        from pg_test_harness import run

        run(_scenario())

    def test_table_owner_cannot_bypass_forced_rls(self, tenant_db, tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory, maintenance_session
        from corebase_core.settings import Settings

        _a, _b = tenants
        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
            # Who owns the table?
            async with maintenance_session(settings) as session:
                owner = (
                    await session.execute(
                        text("SELECT tableowner FROM pg_tables WHERE tablename = 'organizations'")
                    )
                ).first()
                assert owner is not None
                owner_name = str(owner[0])
                assert owner_name in {"corebase_migrator", "postgres"}, owner_name
                # FORCED RLS is in place (even owners are subject).
                forced = (
                    await session.execute(
                        text(
                            "SELECT c.relrowsecurity, c.relforcerowsecurity FROM pg_class c"
                            " WHERE c.relname = 'organizations'"
                        )
                    )
                ).first()
                assert forced == (True, True), forced
            # If the migrator owned the table, FORCE would still confine it —
            # and the runtime role is never the owner. Prove the app role is
            # not an owner (no table-owner bypass).
            async with get_session_factory(settings)() as session:
                current = (await session.execute(text("SELECT current_user"))).first()
                assert current is not None and str(current[0]) != owner_name

        from pg_test_harness import run

        run(_scenario())

    def test_background_jobs_rederive_tenant_context(self, tenant_db, tenants):
        """A worker session with NO ambient context cannot see tenant rows.

        §56: workers re-resolve tenant and authority at execution time. This
        test proves the negative: an unscoped worker connection sees nothing.
        """
        from sqlalchemy import text

        from corebase_core.db import get_session_factory
        from corebase_core.settings import Settings

        _a, _b = tenants
        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
            factory = get_session_factory(settings)
            async with factory() as session:  # worker with no tenant context
                rows = (
                    await session.execute(
                        text("SELECT COUNT(*) FROM event_outbox WHERE published_at IS NULL")
                    )
                ).first()
                assert rows is not None and int(rows[0]) == 0

        from pg_test_harness import run

        run(_scenario())

    def test_audit_log_is_append_only_for_runtime_role(self, tenant_db, tenants):
        from sqlalchemy import text

        from corebase_core.audit import AuditService, verify_chain
        from corebase_core.db import tenant_session
        from corebase_core.settings import Settings

        a, _b = tenants
        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
            # Write a security-sensitive (chained) event through the choke point.
            async with tenant_session(settings, a) as session:
                await AuditService(session).record(
                    tenant_id=a,
                    actor_type="user",
                    actor_id=str(uuid.uuid4()),
                    action="corebase.audit.login_succeeded",
                    resource_type="session",
                )
            async with tenant_session(settings, a, commit=False) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT id, chain_hash FROM audit_log"
                            " WHERE action = 'corebase.audit.login_succeeded'"
                        )
                    )
                ).all()
                assert rows, "sensitive event recorded"
                audit_id = str(rows[0][0])
                # UPDATE/DELETE are blocked by BOTH defense layers (grants
                # deny first; the append-only trigger backs the owner path).
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text("UPDATE audit_log SET action = 'tampered' WHERE id = :id"),
                        {"id": audit_id},
                    )
                message = str(excinfo.value).lower()
                assert "permission denied" in message or "append-only" in message, message
                await session.rollback()  # aborted txn — start clean for next attack
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text("DELETE FROM audit_log WHERE id = :id"),
                        {"id": audit_id},
                    )
                message = str(excinfo.value).lower()
                assert "permission denied" in message or "append-only" in message, message
                await session.rollback()
                # The chain still verifies.
                ok, broken = await verify_chain(session, a)
                assert ok, broken

        from pg_test_harness import run

        run(_scenario())

    def test_tenant_context_does_not_leak_across_sessions(self, tenant_db, tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory
        from corebase_core.settings import Settings

        a, _b = tenants
        settings = Settings(
            database_url=tenant_db.app_dsn,
            database_migrator_url=tenant_db.migrator_dsn,
            env="test",
        )

        async def _scenario() -> None:
            factory = get_session_factory(settings)
            # Session 1 sets A's context (transaction-scoped) then closes.
            async with factory() as session:
                await session.execute(
                    text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                    {"tid": str(a)},
                )
                rows = (await session.execute(text("SELECT COUNT(*) FROM users"))).first()
                assert rows is not None and int(rows[0]) >= 1
            # Session 2 (possibly the same pooled connection) sees no context.
            async with factory() as session:
                current = (
                    await session.execute(
                        text("SELECT current_setting('corebase.tenant_id', true)")
                    )
                ).first()
                assert current is not None and current[0] in (None, ""), current
                rows = (await session.execute(text("SELECT COUNT(*) FROM users"))).first()
                assert rows is not None and int(rows[0]) == 0

        from pg_test_harness import run

        run(_scenario())
