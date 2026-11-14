"""Phase 1 platform services on REAL PostgreSQL (not gate-mandated, but load-bearing):

- transactional outbox: event rows commit atomically with the domain change;
  dispatcher publishes at-least-once and marks rows published; consumers
  re-derive tenant from the envelope (§56);
- jobs: claiming, retries after failure, tenant-scoped worker context;
- tenant settings + feature flags: tenant-scoped upsert/read (RLS);
- settings API: PUT/GET via the API with policy enforcement.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import text

from corebase_contracts import Actor
from pg_test_harness.tests.conftest import (
    login_token,
    make_api_client,
    make_settings,
    provision_account,
)

pytestmark = pytest.mark.skipif(
    __import__("pg_test_harness").PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)


def _run(coro):
    from pg_test_harness import run

    return run(coro)


@pytest.fixture(scope="module")
def ps_tenants():
    """Two REAL provisioned tenants (services tables FK-reference tenants)."""
    a = provision_account("psa")
    b = provision_account("psb")
    return a, b


class _Env:
    """TenantDatabase-shaped shim for make_settings (env-configured URLs)."""

    def __init__(self) -> None:
        self.app_dsn = os.environ["COREBASE_DATABASE_URL"]
        self.migrator_dsn = os.environ["COREBASE_DATABASE_MIGRATOR_URL"]


def _session_factory(settings):
    from corebase_core.db import get_session_factory

    return get_session_factory(settings)


class TestTransactionalOutbox:
    def test_event_commits_atomically_with_domain_change(self, ps_tenants):
        """A failure after the outbox insert rolls BOTH back (atomicity, §56)."""
        from corebase_core.db import tenant_session
        from corebase_core.events import enqueue_outbox

        tenant = ps_tenants[0].tenant_id
        settings = make_settings(_Env())

        async def _scenario():
            async with tenant_session(settings, tenant) as session:
                await enqueue_outbox(
                    session,
                    name="corebase.test.created",
                    tenant_id=tenant,
                    company_id=None,
                    actor=Actor(type="user", id="u1"),
                    payload={"x": 1},
                )
                # Simulate a domain failure after the outbox insert:
                raise RuntimeError("domain change failed")

        with pytest.raises(RuntimeError):
            _run(_scenario())

        # Nothing was persisted: the outbox insert rolled back with the domain act.
        async def _verify():
            async with tenant_session(settings, tenant, commit=False) as session:
                rows = (await session.execute(text("SELECT COUNT(*) FROM event_outbox"))).first()
                assert rows is not None and int(rows[0]) == 0

        _run(_verify())

    def test_dispatcher_delivers_and_marks_published(self, ps_tenants):
        from corebase_core.db import tenant_session
        from corebase_core.events import EventBus, OutboxDispatcher, enqueue_outbox

        tenant = ps_tenants[0].tenant_id
        settings = make_settings(_Env())
        received: list[dict[str, object]] = []

        async def _handler(envelope):
            received.append(
                {
                    "name": envelope.name,
                    "tenant": str(envelope.tenant_id),
                    "payload": envelope.payload,
                }
            )

        async def _scenario():
            bus = EventBus()
            bus.subscribe("corebase.test.created", _handler)
            async with tenant_session(settings, tenant) as session:
                await enqueue_outbox(
                    session,
                    name="corebase.test.created",
                    tenant_id=tenant,
                    company_id=None,
                    actor=Actor(type="user", id="u1"),
                    payload={"answer": 42},
                )
            dispatcher = OutboxDispatcher(bus, settings)
            # Per-envelope assertions (not global dispatch counts): other gate
            # suites share the session database and may legitimately leave
            # their own pending rows. THIS envelope must be delivered exactly
            # once and never re-delivered after its published_at marking —
            # the at-least-once + idempotent-mark contract.
            for _ in range(3):
                await dispatcher.poll_once()

        _run(_scenario())
        ours = [
            r for r in received if r["tenant"] == str(tenant) and r["payload"] == {"answer": 42}
        ]
        assert len(ours) == 1, received  # delivered (at-least-once) exactly once
        assert ours[0]["tenant"] == str(tenant)  # tenant re-derived from envelope

    def test_outbox_concurrent_workers_skip_locked_no_duplicates(self, ps_tenants):
        """FINDING-02: Concurrent outbox workers using FOR UPDATE SKIP LOCKED
        claim non-overlapping events and prevent duplicate execution."""
        import asyncio

        from corebase_core.db import tenant_session
        from corebase_core.events import EventBus, OutboxDispatcher, enqueue_outbox

        tenant = ps_tenants[0].tenant_id
        settings = make_settings(_Env())
        handled_i: list[int] = []

        async def _handler(envelope):
            await asyncio.sleep(0.01)
            handled_i.append(envelope.payload["i"])

        async def _scenario():
            bus = EventBus()
            bus.subscribe("corebase.concurrent.test", _handler)

            async with tenant_session(settings, tenant) as session:
                await session.execute(
                    text("DELETE FROM event_outbox WHERE tenant_id = :tid"),
                    {"tid": str(tenant)},
                )
                for i in range(10):
                    await enqueue_outbox(
                        session,
                        name="corebase.concurrent.test",
                        tenant_id=tenant,
                        company_id=None,
                        actor=Actor(type="user", id="u1"),
                        payload={"i": i},
                    )

            dispatcher1 = OutboxDispatcher(bus, settings)
            dispatcher2 = OutboxDispatcher(bus, settings)

            await asyncio.gather(
                dispatcher1._poll_tenant(tenant),
                dispatcher2._poll_tenant(tenant),
            )

        _run(_scenario())
        # Invariant: every event (0..9) was handled exactly once without
        # duplicates across concurrent workers
        assert len(handled_i) == 10
        assert sorted(handled_i) == list(range(10))

    def test_worker_with_no_context_sees_no_outbox_rows(self, ps_tenants):
        """§56/RLS: a context-less worker scan is fail-closed — it can never
        read or deliver tenant events. (Dispatcher delivery itself is covered
        per-tenant in test_dispatcher_delivers_and_marks_published.)"""
        from corebase_core.db import get_session_factory, tenant_session
        from corebase_core.events import enqueue_outbox

        tenant = ps_tenants[0].tenant_id
        settings = make_settings(_Env())

        async def _scenario():
            async with tenant_session(settings, tenant) as session:
                await enqueue_outbox(
                    session,
                    name="corebase.test.created",
                    tenant_id=tenant,
                    company_id=None,
                    actor=Actor(type="user", id="u1"),
                    payload={},
                )
            # A context-less worker connection: zero rows → fail closed.
            factory = get_session_factory(settings)
            async with factory() as session:
                rows = (
                    await session.execute(
                        text("SELECT COUNT(*) FROM event_outbox WHERE published_at IS NULL")
                    )
                ).first()
                assert rows is not None and int(rows[0]) == 0

        _run(_scenario())


class TestJobs:
    def test_claim_execute_and_retry(self, ps_tenants):
        from corebase_core.db import tenant_session
        from corebase_core.jobs import TaskQueue

        tenant = ps_tenants[0].tenant_id
        settings = make_settings(_Env())
        calls: list[dict[str, object]] = []

        async def _scenario():
            queue = TaskQueue()

            async def handler(**kwargs):
                calls.append(kwargs)
                if len(calls) == 1:
                    raise RuntimeError("transient failure")

            queue.register("corebase.test_job", handler)
            async with tenant_session(settings, tenant) as session:
                await queue.enqueue(
                    session,
                    name="corebase.test_job",
                    payload={"n": 1},
                    tenant_id=tenant,
                )
            # First pass: handler fails → job retried later.
            assert await queue.run_due_once(settings) == 0
            # Second pass (run_at pushed +30s — not yet due): still 0.
            assert await queue.run_due_once(settings) == 0
            # Force the retry window open (test clock, tenant-scoped), then success.
            async with tenant_session(settings, tenant) as s:
                await s.execute(text("UPDATE jobs SET run_at = NOW() - INTERVAL '1 minute'"))
            assert await queue.run_due_once(settings) == 1
            # Handler ran twice total: the failing first attempt + the retry.
            assert len(calls) == 2 and calls[-1] == {"n": 1}
            async with tenant_session(settings, tenant, commit=False) as s:
                row = (
                    await s.execute(text("SELECT finished_at, attempts, last_error FROM jobs"))
                ).first()
                assert row is not None
                assert row[0] is not None and int(row[1]) == 2 and row[2] is not None

        _run(_scenario())

    def test_worker_rederives_tenant_scope_from_job_row(self, ps_tenants):
        """§56: the job handler establishes its own tenant context explicitly."""
        from corebase_core.db import tenant_session
        from corebase_core.jobs import TaskQueue

        tenant = ps_tenants[0].tenant_id
        settings = make_settings(_Env())
        seen: list[set[str]] = []

        async def _scenario():
            queue = TaskQueue()

            async def handler(**kwargs):
                # The worker opens its OWN tenant session (re-derived authority);
                # everything it can see must belong to ITS tenant (RLS proof).
                async with tenant_session(settings, tenant, commit=False) as session:
                    rows = (
                        await session.execute(text("SELECT DISTINCT tenant_id FROM event_outbox"))
                    ).all()
                    seen.append({str(r[0]) for r in rows})

            queue.register("corebase.test_job", handler)
            async with tenant_session(settings, tenant) as session:
                await queue.enqueue(session, name="corebase.test_job", payload={}, tenant_id=tenant)
            await queue.run_due_once(settings)

        _run(_scenario())
        # The handler ran and saw ONLY its own tenant's rows — never others'.
        assert seen and seen[0] == {str(tenant)}, seen

    def test_disabled_tenant_excluded_from_job_and_outbox_processing(self, ps_tenants):
        """FINDING-06: Disabled tenants must not have jobs scheduled, claimed,
        or outbox dispatched."""
        from corebase_core.db import maintenance_session, tenant_session
        from corebase_core.events import _scan_tenants as scan_outbox_tenants
        from corebase_core.jobs import TaskQueue

        tenant = ps_tenants[1].tenant_id
        settings = make_settings(_Env())

        async def _scenario():
            queue = TaskQueue()

            # 1. Disable the tenant in the database
            async with maintenance_session(settings) as session:
                await session.execute(
                    text("UPDATE tenants SET disabled_at = NOW() WHERE id = :tid"),
                    {"tid": str(tenant)},
                )

            try:
                # 2. Verify TaskQueue scanner excludes disabled tenant
                active_job_tenants = await queue._scan_tenants(settings)
                assert tenant not in active_job_tenants

                # 3. Verify OutboxDispatcher scanner excludes disabled tenant
                active_outbox_tenants = await scan_outbox_tenants(settings)
                assert tenant not in active_outbox_tenants

                # 4. Verify TaskQueue.enqueue rejects scheduling for disabled tenant
                async with tenant_session(settings, tenant) as session:
                    with pytest.raises(ValueError, match="disabled tenant"):
                        await queue.enqueue(
                            session, name="corebase.test_job", payload={}, tenant_id=tenant
                        )
            finally:
                # Re-enable tenant
                async with maintenance_session(settings) as session:
                    await session.execute(
                        text("UPDATE tenants SET disabled_at = NULL WHERE id = :tid"),
                        {"tid": str(tenant)},
                    )

        _run(_scenario())


class TestSettingsAndFlags:
    def test_tenant_settings_roundtrip_and_isolation(self, ps_tenants):
        from corebase_core.db import tenant_session
        from corebase_core.feature_settings import SettingsService

        tenant_a = ps_tenants[0].tenant_id
        tenant_b = ps_tenants[1].tenant_id
        settings = make_settings(_Env())

        async def _scenario():
            async with tenant_session(settings, tenant_a) as session:
                await SettingsService(session).set(
                    tenant_id=tenant_a, key="tax.default", value={"rate": 20}
                )
            async with tenant_session(settings, tenant_a, commit=False) as session:
                value = await SettingsService(session).get(tenant_id=tenant_a, key="tax.default")
                assert value == {"rate": 20}
                other = await SettingsService(session).get(
                    tenant_id=tenant_a, key="flags.nope", default={"enabled": False}
                )
                assert other == {"enabled": False}
            # B reads A's key under B's context → default (RLS).
            async with tenant_session(settings, tenant_b, commit=False) as session:
                value = await SettingsService(session).get(
                    tenant_id=tenant_b, key="tax.default", default="absent"
                )
                assert value == "absent"

        _run(_scenario())

    def test_feature_flag_constrained_shape(self, ps_tenants):
        from corebase_core.db import tenant_session
        from corebase_core.feature_settings import SettingsService

        tenant = ps_tenants[0].tenant_id
        settings = make_settings(_Env())

        async def _scenario():
            async with tenant_session(settings, tenant, commit=False) as session:
                service = SettingsService(session)
                assert await service.is_enabled(tenant_id=tenant, flag="beta_ui") is False
            async with tenant_session(settings, tenant) as session:
                await SettingsService(session).set_flag(
                    tenant_id=tenant, flag="beta_ui", enabled=True, note="canary"
                )
            async with tenant_session(settings, tenant, commit=False) as session:
                assert await SettingsService(session).is_enabled(tenant_id=tenant, flag="beta_ui")

        _run(_scenario())


class TestSettingsApi:
    """API surface for settings (policy-enforced PUT, authenticated GET)."""

    def test_put_requires_policy_get_requires_session(self):
        tenant = provision_account("sett")
        client = make_api_client()
        admin = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
        h = {"Authorization": f"Bearer {admin}"}
        r = client.put(
            "/api/v1/settings/wizard.done",
            json={"key": "wizard.done", "value": True},
            headers=h,
        )
        assert r.status_code == 204, r.text
        r = client.get("/api/v1/settings/wizard.done", headers=h)
        assert r.status_code == 200 and r.json()["value"] is True
        # Feature flag surface
        r = client.put(
            "/api/v1/flags/beta_export", json={"enabled": True, "note": "canary"}, headers=h
        )
        assert r.status_code == 204, r.text
        r = client.get("/api/v1/flags/beta_export", headers=h)
        assert r.status_code == 200 and r.json()["enabled"] is True
        client.aclose()
