"""REAL-PostgreSQL audit hash-chain concurrency gate (F-02 regression proof).

The master directive requires more than "a lock was added": the chain must
verify in the SAME canonical order in which it is constructed, under REAL
concurrent same-tenant writers, on REAL PostgreSQL (nothing mocked, no
SQLite, no SQL-string inspection).

Proven here on an ephemeral cluster with the REAL migration chain:
- several hash-chained events recorded in ONE transaction verify canonically
  (bootstrap-style bursts — the same-millisecond ordering hazard);
- many independent concurrent transactions appending chained events to the
  SAME tenant produce exactly one valid chain (no fork, no lost event, no
  ordering ambiguity), while a second tenant's chain stays independent;
- the append-only defenses remain intact for the runtime role.

Threading note: the harness's ``run()`` disposes the process-wide cached
engines on every call, so concurrent workers build their OWN engine/pool and
run through :func:`pg_test_harness.run_isolated` — this simultaneously
exercises pooled/reused DB connections under concurrent tenant contexts
(master directive §13) without cross-thread cache interference.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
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


@pytest.fixture(scope="module")
def conc_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("conca")
    b = provision_account("concb")
    return a, b


class TestAuditChainConcurrency:
    def test_single_transaction_burst_verifies_canonically(self, conc_tenants):
        """Several chained events in ONE transaction (same millisecond) must
        verify in construction order — the bootstrap/provisioning shape."""
        from corebase_core.audit import AuditService, verify_chain
        from corebase_core.db import tenant_session

        tenant = conc_tenants[0].tenant_id
        settings = _make_settings()

        async def _scenario() -> None:
            async with tenant_session(settings, tenant) as session:
                audit = AuditService(session)
                for i in range(12):
                    await audit.record(
                        tenant_id=tenant,
                        actor_type="system",
                        actor_id="burst",
                        action="corebase.audit.login_succeeded",
                        resource_type="session",
                        context={"seq": i},
                    )

        _run(_scenario())

        async def _verify() -> None:
            async with tenant_session(settings, tenant, commit=False) as session:
                ok, broken = await verify_chain(session, tenant)
            assert ok, broken

        _run(_verify())

    def test_concurrent_same_tenant_writers_keep_one_valid_chain(self, conc_tenants):
        """N threads x M chained appends each: all events persist, the chain
        stays single and valid, and occurred_at is strictly increasing in
        construction (canonical) order — no fork, no lost event."""
        from sqlalchemy import text

        from corebase_core.audit import AuditService, verify_chain
        from corebase_core.db import tenant_session

        tenant = conc_tenants[0].tenant_id
        settings = _make_settings()
        threads_count = 6
        per_thread = 4
        errors: list[str] = []

        def _worker(worker_id: int) -> None:
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

            from pg_test_harness import run_isolated

            dsn = settings.database_url.get_secret_value().replace(
                "postgresql://", "postgresql+psycopg://"
            )

            async def _burst() -> None:
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(tenant)},
                        )
                        audit = AuditService(session)
                        for i in range(per_thread):
                            await audit.record(
                                tenant_id=tenant,
                                actor_type="user",
                                actor_id=f"worker-{worker_id}",
                                action="corebase.audit.login_succeeded",
                                resource_type="session",
                                context={"worker": worker_id, "seq": i},
                            )
                        await session.commit()
                finally:
                    await engine.dispose()

            try:
                run_isolated(_burst())
            except Exception as exc:  # pragma: no cover - surfaced via assertion
                errors.append(f"worker {worker_id}: {exc!r}")

        threads = [threading.Thread(target=_worker, args=(w,)) for w in range(threads_count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        assert not errors, errors

        async def _verify() -> None:
            async with tenant_session(settings, tenant, commit=False) as session:
                ok, broken = await verify_chain(session, tenant)
                stamps = (
                    await session.execute(
                        text(
                            "SELECT occurred_at FROM audit_log WHERE tenant_id = :tid"
                            " AND chain_hash IS NOT NULL ORDER BY occurred_at ASC"
                        ),
                        {"tid": str(tenant)},
                    )
                ).all()
                count = (
                    await session.execute(
                        text(
                            "SELECT COUNT(*) FROM audit_log WHERE tenant_id = :tid"
                            " AND chain_hash IS NOT NULL"
                        ),
                        {"tid": str(tenant)},
                    )
                ).scalar_one()
            assert ok, broken
            # Canonical order is STRICTLY time-ordered: equal timestamps with a
            # random id tiebreak would make verification order ambiguous (the
            # pre-fix defect). Fixed-width canonical strings sort chronologically.
            ordered = [str(r[0]) for r in stamps]
            assert ordered == sorted(ordered), "canonical order must be time order"
            assert len(set(ordered)) == len(ordered), "timestamps must be unique"
            # Every appended event persisted (baseline + threads x per_thread).
            assert int(count) >= threads_count * per_thread, count

        _run(_verify())

    def test_different_tenants_do_not_serialize_each_other(self, conc_tenants):
        """Advisory locks are per-tenant: tenant B's chained writes proceed
        while tenant A holds its lock (independence, not global serialization),
        and A's re-entrant acquisition inside its own transaction works."""
        from sqlalchemy import text

        from corebase_core.audit import (
            AuditService,
            tenant_chain_lock_key,
            verify_chain,
        )
        from corebase_core.db import get_session_factory, tenant_session

        tenant_a, tenant_b = (t.tenant_id for t in conc_tenants)
        settings = _make_settings()

        async def _scenario() -> None:
            factory = get_session_factory(settings)
            # Hold A's chain lock inside an open transaction…
            async with factory() as hold:
                await hold.execute(
                    text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                    {"tid": str(tenant_a)},
                )
                await hold.execute(
                    text("SELECT pg_advisory_xact_lock(:key)"),
                    {"key": tenant_chain_lock_key(tenant_a)},
                )
                # …while B records a chained event (must NOT block).
                async with tenant_session(settings, tenant_b) as session_b:
                    await AuditService(session_b).record(
                        tenant_id=tenant_b,
                        actor_type="system",
                        actor_id="cross-tenant",
                        action="corebase.audit.login_succeeded",
                        resource_type="session",
                    )
                # A's own re-entrant lock acquisition inside the SAME
                # transaction must also proceed (re-entrancy proof).
                audit_a = AuditService(hold)
                await audit_a.record(
                    tenant_id=tenant_a,
                    actor_type="system",
                    actor_id="lock-holder",
                    action="corebase.audit.login_succeeded",
                    resource_type="session",
                )

        _run(_scenario())

        async def _verify() -> None:
            for tenant in (tenant_a, tenant_b):
                async with tenant_session(settings, tenant, commit=False) as session:
                    ok, broken = await verify_chain(session, tenant)
                assert ok, broken

        _run(_verify())

    def test_append_only_defenses_hold_after_concurrency(self, conc_tenants):
        from sqlalchemy import text

        from corebase_core.db import tenant_session

        tenant = conc_tenants[0].tenant_id
        settings = _make_settings()

        async def _scenario() -> None:
            async with tenant_session(settings, tenant, commit=False) as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT id FROM audit_log WHERE tenant_id = :tid"
                            " AND chain_hash IS NOT NULL LIMIT 1"
                        ),
                        {"tid": str(tenant)},
                    )
                ).first()
                assert row is not None
                audit_id = str(row[0])
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text("UPDATE audit_log SET action = 'tampered' WHERE id = :id"),
                        {"id": audit_id},
                    )
                message = str(excinfo.value).lower()
                assert "permission denied" in message or "append-only" in message, message
                await session.rollback()
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text("DELETE FROM audit_log WHERE id = :id"),
                        {"id": audit_id},
                    )
                message = str(excinfo.value).lower()
                assert "permission denied" in message or "append-only" in message, message

        _run(_scenario())
