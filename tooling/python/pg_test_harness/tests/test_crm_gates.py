"""Phase 3 CRM — real-PostgreSQL gate suite (§30 "2 — CRM" exit criteria).

Extends the Phase 1/2 gate discipline to the first business module:
- module lifecycle: register/available/install/consent/enable through the REAL
  ModuleRegistry API with the CRM manifest (enable without consent refused);
- install granted NOTHING to any user (§32): a freshly provisioned principal
  with NO CRM permissions is 403 on every CRM mutation route;
- authorization matrix: 401 unauthenticated / 403 unauthorized (genuine
  restricted principal) / 201 authorized; existing-vs-random UUID identical
  (no existence oracle); client tenant injection 422;
- tenant isolation: FORCE RLS + fail-closed on all four CRM tables; cross-
  tenant SELECT/UPDATE/DELETE fail; cross-tenant composite-FK construction
  fails even via the migrator path (integrity independent of RLS);
- the Foundation boundary holds from the module side: qualification demands
  the Foundation's parties.manage permission (dual choke point);
- events: deal mutations appear in event_outbox with the typed names;
- concurrency: concurrent deal closure yields exactly one outcome.

Composition: the app under test mirrors main.py — foundation + CRM routers
mounted explicitly on top of the Platform Core (INV-01 intact).
"""

from __future__ import annotations

import threading
import uuid
from typing import Any

import pytest

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed - real-PostgreSQL gate cannot run",
)

CRM_TABLES = (
    "crm_contacts",
    "crm_leads",
    "crm_deals",
    "crm_activities",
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


def _make_crm_client():
    """Sync API facade over the REAL composed deployment app (main.py shape)."""

    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient

        from corebase_business_foundation import foundation_routers
        from corebase_core.api.app import create_app
        from corebase_crm import router_crm

        transport = ASGITransport(app=create_app(extra_routers=(*foundation_routers(), router_crm)))
        return AsyncClient(transport=transport, base_url="http://testserver")

    from pg_test_harness.tests.conftest import SyncApi, run_coro

    return SyncApi(run_coro(_make()))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def crm_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("crma")
    b = provision_account("crmb")
    return a, b


@pytest.fixture(scope="module")
def crm_clients(crm_tenants):
    """Real composed app + tenant A's admin Bearer token."""
    from pg_test_harness.tests.conftest import clear_cookies_of, login_token

    a, _b = crm_tenants
    client = _make_crm_client()
    clear_cookies_of(client)
    token_a = login_token(client, a.slug, a.admin_email, a.admin_password)
    return client, token_a


def _seed_party(settings, tenant_id):
    """Migrator-path seeding of a person party (referential anchor)."""

    async def _seed() -> str:
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        party_id = str(uuid.uuid4())
        async with maintenance_session(settings) as session:
            await session.execute(
                text(
                    "INSERT INTO parties (id, tenant_id, party_kind, person_name)"
                    " VALUES (:id, :tid, 'person', 'Seed Person')"
                ),
                {"id": party_id, "tid": str(tenant_id)},
            )
        return party_id

    return _run(_seed())


class TestGateCrmModuleLifecycle:
    """§30 exit gate: the CRM module goes through the REAL lifecycle."""

    def test_crm_manifest_registers_and_enables_with_consent(self, crm_clients):
        from corebase_crm import CRM_MANIFEST, CRM_MODULE_NAME

        client, token_a = crm_clients
        auth = _auth(token_a)
        r = client.post("/api/v1/modules/register", json={"manifest": CRM_MANIFEST}, headers=auth)
        assert r.status_code == 201, r.text
        r = client.post("/api/v1/modules/available", json={"module": CRM_MODULE_NAME}, headers=auth)
        assert r.status_code == 200, r.text
        r = client.post("/api/v1/modules/install", json={"module": CRM_MODULE_NAME}, headers=auth)
        assert r.status_code == 200, r.text
        # enable WITHOUT consent is refused (INV-13)
        r = client.post("/api/v1/modules/enable", json={"module": CRM_MODULE_NAME}, headers=auth)
        assert r.status_code == 409, r.text
        declared = [p["key"] for p in CRM_MANIFEST["permissions"]]
        r = client.post(
            "/api/v1/modules/consent/grant",
            json={"module": CRM_MODULE_NAME, "permissions": declared},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        r = client.post("/api/v1/modules/enable", json={"module": CRM_MODULE_NAME}, headers=auth)
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "enabled"


class TestGateCrmAuthorizationMatrix:
    """401/403/201 + no existence oracle + no client tenant authority."""

    def test_unauthenticated_is_401(self, crm_clients):
        client, _t = crm_clients
        for method, path, kwargs in (
            ("post", "/api/v1/crm/leads", {"json": {"display_name": "X"}}),
            ("post", "/api/v1/crm/deals", {"json": {"title": "X", "party_id": str(uuid.uuid4())}}),
            (
                "post",
                "/api/v1/crm/contacts",
                {"json": {"party_id": str(uuid.uuid4()), "display_name": "X"}},
            ),
            (
                "post",
                "/api/v1/crm/activities",
                {
                    "json": {
                        "subject_type": "lead",
                        "subject_id": str(uuid.uuid4()),
                        "subject_title": "t",
                    }
                },
            ),
        ):
            r = getattr(client, method)(path, **kwargs)
            assert r.status_code == 401, (path, r.status_code)

    def test_install_granted_nothing_and_restricted_principal_is_403(
        self, crm_clients, crm_tenants
    ):
        """§32: even with the module enabled, a principal without CRM
        permissions is 403 — installed != authorized."""
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = crm_tenants
        client, _t = crm_clients
        email = f"restricted-{uuid.uuid4().hex[:8]}@crma.test"
        seed_user(
            a.tenant_id,
            email=email,
            password="restricted-pw-1",
            display_name="Restricted Principal",
            permissions=("corebase.audit.read",),  # NO CRM permissions
        )
        token = login_token(client, a.slug, email, "restricted-pw-1")
        auth = _auth(token)
        for method, path, kwargs in (
            ("post", "/api/v1/crm/leads", {"json": {"display_name": "Nope"}}),
            (
                "post",
                "/api/v1/crm/deals",
                {"json": {"title": "Nope", "party_id": str(uuid.uuid4())}},
            ),
            (
                "post",
                "/api/v1/crm/contacts",
                {"json": {"party_id": str(uuid.uuid4()), "display_name": "N"}},
            ),
            ("get", "/api/v1/crm/leads", {}),
        ):
            r = getattr(client, method)(path, headers=auth, **kwargs)
            assert r.status_code == 403, (path, r.status_code, r.text)

    def test_authorized_admin_succeeds_and_no_existence_oracle(self, crm_clients, crm_tenants):
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = crm_tenants
        client, token_a = crm_clients
        auth_a = _auth(token_a)
        r = client.post("/api/v1/crm/leads", json={"display_name": "Matrix Lead"}, headers=auth_a)
        assert r.status_code == 201, r.text
        existing_lead_id = r.json()["id"]

        email = f"restricted-{uuid.uuid4().hex[:8]}@crma.test"
        seed_user(
            a.tenant_id,
            email=email,
            password="restricted-pw-1",
            display_name="Restricted Probe",
            permissions=("corebase.audit.read",),
        )
        token = login_token(client, a.slug, email, "restricted-pw-1")
        auth_r = _auth(token)

        # Existing vs random UUID: identical denial for the unauthorized
        # principal (no protected-resource existence disclosure).
        r_existing = client.post(f"/api/v1/crm/leads/{existing_lead_id}/qualify", headers=auth_r)
        r_random = client.post(f"/api/v1/crm/leads/{uuid.uuid4()}/qualify", headers=auth_r)
        assert r_existing.status_code == r_random.status_code == 403
        assert r_existing.json() == r_random.json()

        # Complement: the permitted admin qualifies the same lead successfully.
        r_ok = client.post(f"/api/v1/crm/leads/{existing_lead_id}/qualify", headers=auth_a)
        assert r_ok.status_code == 200, r_ok.text
        body = r_ok.json()
        assert body["party_id"] != body["lead_id"]
        assert body["contact_id"] != body["lead_id"]

    def test_client_tenant_injection_is_never_authoritative(self, crm_clients):
        client, token_a = crm_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/crm/leads",
            json={"display_name": "Injected", "tenant_id": str(uuid.uuid4())},
            headers=auth,
        )
        assert r.status_code == 422, r.text


class TestGateCrmTenantIsolation:
    """FORCE RLS, fail-closed context, cross-tenant DML denials."""

    def test_all_crm_tables_force_rls(self, crm_tenants):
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
                        {"tables": list(CRM_TABLES)},
                    )
                ).all()
                assert len(rows) == len(CRM_TABLES), rows
                for name, rls, forced in rows:
                    assert (rls, forced) == (True, True), name

        _run(_check())

    def test_missing_tenant_context_fails_closed(self, crm_tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            async with factory() as session:
                count = (await session.execute(text("SELECT count(*) FROM crm_deals"))).scalar()
                assert count == 0
                try:
                    await session.execute(
                        text(
                            "INSERT INTO crm_leads (id, tenant_id, display_name, status)"
                            " VALUES (gen_random_uuid(), gen_random_uuid(), 'Ghost', 'open')"
                        )
                    )
                except Exception as exc:
                    assert "row-level security" in str(exc).lower()
                else:
                    pytest.fail("write without tenant context succeeded")

        _run(_check())

    def test_cross_tenant_reads_updates_deletes_fail(self, crm_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session, tenant_session

        a, b = crm_tenants
        settings = _make_settings()
        party_id = _seed_party(settings, a.tenant_id)

        async def _setup() -> str:
            async with tenant_session(settings, a.tenant_id) as session:
                from corebase_core import AuditService
                from corebase_crm import CrmLeadService

                class _Allow:
                    def require(self, permission: str) -> None:
                        return None

                lead_id = await CrmLeadService(session).create_lead(
                    tenant_id=a.tenant_id,
                    policy=_Allow(),  # type: ignore[arg-type]
                    audit=AuditService(session),
                    actor={"type": "user", "id": "seed"},
                    actor_id="seed",
                    display_name="Isolation Lead",
                )
                return str(lead_id)

        # The allow-all policy shim above bypasses the choke point ONLY for
        # this seed (service-level contract, not the API); the API-level
        # authorization matrix is proven separately.
        lead_id = _run(_setup())

        async def _check() -> None:
            async with tenant_session(settings, b.tenant_id, commit=False) as session:
                seen = (
                    await session.execute(
                        text("SELECT count(*) FROM crm_leads WHERE id = :lid"),
                        {"lid": lead_id},
                    )
                ).scalar()
                assert seen == 0
                upd = await session.execute(
                    text("UPDATE crm_leads SET display_name = 'HACKED' WHERE id = :lid"),
                    {"lid": lead_id},
                )
                assert upd.rowcount == 0  # type: ignore[attr-defined]
                dele = await session.execute(
                    text("DELETE FROM crm_leads WHERE id = :lid"), {"lid": lead_id}
                )
                assert dele.rowcount == 0  # type: ignore[attr-defined]
                await session.rollback()
            async with maintenance_session(settings) as session:
                name = (
                    await session.execute(
                        text("SELECT display_name FROM crm_leads WHERE id = :lid"),
                        {"lid": lead_id},
                    )
                ).scalar()
                assert name == "Isolation Lead"

        _run(_check())
        del party_id

    def test_cross_tenant_composite_fk_fails_even_for_migrator(self, crm_tenants):
        """ADR-0020 §7: the constraint fires regardless of RLS — proven via
        the RLS-exempt maintenance path."""
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, b = crm_tenants
        settings = _make_settings()
        party_a = _seed_party(settings, a.tenant_id)

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO crm_contacts"
                            " (id, tenant_id, party_id, display_name)"
                            " VALUES (gen_random_uuid(), :tid, :pid, 'Smuggled')"
                        ),
                        {"tid": str(b.tenant_id), "pid": party_a},
                    )
                except Exception as exc:
                    msg = str(exc).lower()
                    assert "fk_crm_contacts_party" in msg or "foreign key" in msg, msg
                else:
                    pytest.fail("cross-tenant contact insert succeeded (migrator path)")

        _run(_check())

    def test_runtime_role_cannot_touch_crm_ddl(self, crm_tenants):
        from sqlalchemy import text

        from corebase_core.db import get_session_factory

        settings = _make_settings()

        async def _check() -> None:
            factory = get_session_factory(settings)
            for attack in (
                "ALTER TABLE crm_deals DISABLE ROW LEVEL SECURITY",
                "TRUNCATE crm_deals",
                "DROP TABLE crm_leads",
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


class TestGateCrmFoundationBoundary:
    """The module/foundation join: qualification demands BOTH permission sets."""

    def test_qualification_requires_foundation_parties_manage(self, crm_clients, crm_tenants):
        """A principal holding crm.lead.manage but NOT the Foundation's
        parties.manage is denied by the FOUNDATION's own choke point — the
        dual enforcement of the sanctioned seam."""
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = crm_tenants
        client, token_a = crm_clients
        auth_a = _auth(token_a)
        r = client.post("/api/v1/crm/leads", json={"display_name": "Boundary Lead"}, headers=auth_a)
        assert r.status_code == 201, r.text
        lead_id = r.json()["id"]

        email = f"crm-only-{uuid.uuid4().hex[:8]}@crma.test"
        seed_user(
            a.tenant_id,
            email=email,
            password="restricted-pw-1",
            display_name="CRM-only Principal",
            permissions=(
                "corebase.crm.lead.read",
                "corebase.crm.lead.manage",
                # deliberately NO corebase.foundation.parties.manage
            ),
        )
        token = login_token(client, a.slug, email, "restricted-pw-1")
        r = client.post(f"/api/v1/crm/leads/{lead_id}/qualify", headers=_auth(token))
        assert r.status_code == 403, r.text
        # The denial must not reveal whether the Foundation or CRM refused.
        assert "forbidden" in r.text.lower()

        # Complement: a principal holding BOTH permission sets qualifies.
        email2 = f"full-{uuid.uuid4().hex[:8]}@crma.test"
        seed_user(
            a.tenant_id,
            email=email2,
            password="restricted-pw-1",
            display_name="Full Principal",
            permissions=(
                # Qualification is a COMPOUND act: the lead service demands
                # lead.manage, the Foundation demands parties.manage, and the
                # created contact demands contact.manage (each through its own
                # choke point — deny-by-default compounds correctly).
                "corebase.crm.lead.read",
                "corebase.crm.lead.manage",
                "corebase.crm.contact.manage",
                "corebase.foundation.parties.manage",
            ),
        )
        token2 = login_token(client, a.slug, email2, "restricted-pw-1")
        r2 = client.post(f"/api/v1/crm/leads/{lead_id}/qualify", headers=_auth(token2))
        assert r2.status_code == 200, r2.text


class TestGateCrmDealFlow:
    """Deal lifecycle: exact value, stage moves, close semantics, events."""

    def test_deal_lifecycle_events_and_exact_value(self, crm_clients, crm_tenants):
        from sqlalchemy import text

        from corebase_core.db import tenant_session

        a, _b = crm_tenants
        settings = _make_settings()
        party_id = _seed_party(settings, a.tenant_id)
        client, token_a = crm_clients
        auth = _auth(token_a)

        r = client.post(
            "/api/v1/crm/deals",
            json={
                "title": "Exact Deal",
                "party_id": party_id,
                "expected_value": "4200.500000",
                "currency": "USD",
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        deal = r.json()
        assert deal["expected_value"] == "4200.500000"
        assert deal["currency"] == "USD"
        assert deal["status"] == "open"
        deal_id = deal["id"]

        # float payload is 422 (string-only field, closed schema)
        r = client.post(
            "/api/v1/crm/deals",
            json={"title": "F", "party_id": party_id, "expected_value": 1.5},
            headers=auth,
        )
        assert r.status_code == 422, r.text

        # stage move then close
        r = client.post(
            f"/api/v1/crm/deals/{deal_id}/stage", json={"stage": "proposal"}, headers=auth
        )
        assert r.status_code == 204, r.text
        r = client.post(f"/api/v1/crm/deals/{deal_id}/close", json={"outcome": "won"}, headers=auth)
        assert r.status_code == 204, r.text
        # closing twice conflicts (never 500)
        r = client.post(
            f"/api/v1/crm/deals/{deal_id}/close", json={"outcome": "lost"}, headers=auth
        )
        assert r.status_code == 409, r.text

        # typed events in the ONE outbox (same transaction as the changes)
        async def _events() -> list[str]:
            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text("SELECT name FROM event_outbox ORDER BY occurred_at ASC")
                    )
                ).all()
                return [str(r0[0]) for r0 in rows]

        names = _run(_events())
        assert "crm.deal.created" in names
        assert "crm.deal.stage.changed" in names
        assert "crm.deal.won" in names

    def test_concurrent_close_yields_exactly_one_outcome(self, crm_clients, crm_tenants):
        """Adversarial concurrency: N independent transactions close the SAME
        open deal with different outcomes simultaneously. The guarded UPDATE
        (``WHERE status = 'open'``) serializes on the row lock: exactly one
        winner commits, every loser must observe zero rows (state conflict),
        and the final status is exactly one of the committed outcomes.
        Uses the F-1 house pattern: one isolated engine + tenant context per
        worker (no shared client/event-loop state across threads)."""
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, _b = crm_tenants
        settings = _make_settings()
        party_id = _seed_party(settings, a.tenant_id)
        client, token_a = crm_clients
        auth = _auth(token_a)
        r = client.post(
            "/api/v1/crm/deals", json={"title": "Race Deal", "party_id": party_id}, headers=auth
        )
        assert r.status_code == 201, r.text
        deal_id = r.json()["id"]

        committed: list[str] = []
        conflicted: list[str] = []
        lock = threading.Lock()

        def _close(outcome: str) -> None:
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
                        result = await session.execute(
                            text(
                                "UPDATE crm_deals SET status = :outcome, closed_at = NOW()"
                                " WHERE id = :did AND status = 'open'"
                            ),
                            {"outcome": outcome, "did": deal_id},
                        )
                        if result.rowcount == 1:  # type: ignore[attr-defined]
                            await session.commit()
                            with lock:
                                committed.append(outcome)
                        else:
                            await session.rollback()
                            with lock:
                                conflicted.append(outcome)
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        threads = [
            threading.Thread(target=_close, args=(o,)) for o in ("won", "lost", "won", "lost")
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)

        # Exactly one winner; every loser observed zero rows (no double close,
        # no silent overwrite); no worker crashed.
        assert len(committed) == 1, (committed, conflicted)
        assert len(conflicted) == 3, (committed, conflicted)

        async def _outcome() -> str:
            async with maintenance_session(settings) as session:
                row = (
                    await session.execute(
                        text("SELECT status FROM crm_deals WHERE id = :did"),
                        {"did": deal_id},
                    )
                ).first()
                assert row is not None
                return str(row[0])

        assert _run(_outcome()) == committed[0]


class TestGateCrmQualificationRollback:
    """A failed qualification must leave NO partial identity behind."""

    def test_failed_qualification_rolls_back_atomically(self, crm_clients, crm_tenants):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, _b = crm_tenants
        settings = _make_settings()
        client, token_a = crm_clients
        auth = _auth(token_a)

        # Counters before the failed attempt.
        async def _counts() -> tuple[int, int]:
            async with maintenance_session(settings) as session:
                parties = (await session.execute(text("SELECT count(*) FROM parties"))).scalar()
                contacts = (
                    await session.execute(text("SELECT count(*) FROM crm_contacts"))
                ).scalar()
                assert parties is not None and contacts is not None
                return int(parties), int(contacts)

        before = _run(_counts())

        # Missing Foundation permission → the whole qualification transaction
        # must roll back: no party, no contact, lead still open.
        from pg_test_harness.tests.conftest import login_token, seed_user

        r = client.post("/api/v1/crm/leads", json={"display_name": "Rollback Lead"}, headers=auth)
        assert r.status_code == 201, r.text
        lead_id = r.json()["id"]
        email = f"partial-{uuid.uuid4().hex[:8]}@crma.test"
        seed_user(
            a.tenant_id,
            email=email,
            password="restricted-pw-1",
            display_name="Partial Principal",
            permissions=("corebase.crm.lead.manage",),  # no foundation perm
        )
        token = login_token(client, a.slug, email, "restricted-pw-1")
        r = client.post(f"/api/v1/crm/leads/{lead_id}/qualify", headers=_auth(token))
        assert r.status_code == 403, r.text

        after = _run(_counts())
        assert after == before  # nothing leaked

        async def _status() -> str:
            async with maintenance_session(settings) as session:
                row = (
                    await session.execute(
                        text("SELECT status FROM crm_leads WHERE id = :lid"),
                        {"lid": lead_id},
                    )
                ).first()
                assert row is not None
                return str(row[0])

        assert _run(_status()) == "open"


class TestGateCrmDealValueBoundaryApi:
    """M-1/M-2/M-NEW regression at the HTTP boundary: an integer magnitude
    that cannot fit NUMERIC(20,6) (plain or extreme-exponent), and an
    unpaired value/currency, are canonical 422s — never a database
    NumericValueOutOfRange, never a raw decimal.InvalidOperation (both
    surfaced as unhandled 500s on the pre-remediation candidate), and never
    silent field dropping (currency-only used to return 201 with
    ``currency: null``). All tests FAIL on the pre-remediation candidate."""

    def test_unrepresentable_magnitude_is_422_never_500(self, crm_clients, crm_tenants):
        a, _b = crm_tenants
        settings = _make_settings()
        party_id = _seed_party(settings, a.tenant_id)
        client, token_a = crm_clients
        auth = _auth(token_a)
        for amount in ("100000000000000", "1e14", "99999999999999999999"):
            r = client.post(
                "/api/v1/crm/deals",
                json={
                    "title": "Overflow",
                    "party_id": party_id,
                    "expected_value": amount,
                    "currency": "USD",
                },
                headers=auth,
            )
            assert r.status_code == 422, (amount, r.status_code, r.text[:200])
        # The exact column capacity IS accepted and persists unchanged.
        r = client.post(
            "/api/v1/crm/deals",
            json={
                "title": "Max Valid",
                "party_id": party_id,
                "expected_value": "99999999999999.999999",
                "currency": "USD",
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        assert r.json()["expected_value"] == "99999999999999.999999"

    def test_extreme_exponent_is_422_never_500(self, crm_clients, crm_tenants):
        """M-NEW regression: very-large-exponent expected_value inputs whose
        quantized form exceeds the Decimal context precision ("1e22",
        "1e300") used to raise a raw decimal.InvalidOperation from quantize()
        BEFORE the magnitude check executed — an ArithmeticError the API's
        CrmDealError mapping never saw, surfacing as an unhandled 500 (under
        ASGITransport the exception propagates instead of a response).
        Post-fix the magnitude gate rejects them as canonical 422s. This test
        FAILS on the pre-remediation candidate."""
        a, _b = crm_tenants
        settings = _make_settings()
        party_id = _seed_party(settings, a.tenant_id)
        client, token_a = crm_clients
        auth = _auth(token_a)
        for amount in ("1e22", "1E+22", "1e28", "1e100", "1e300", "1e9999"):
            r = client.post(
                "/api/v1/crm/deals",
                json={
                    "title": "Extreme Exponent",
                    "party_id": party_id,
                    "expected_value": amount,
                    "currency": "USD",
                },
                headers=auth,
            )
            assert r.status_code == 422, (amount, r.status_code, r.text[:200])
            assert "exceeds the 14-digit integer" in r.text, (amount, r.text[:200])
        # Exponent NOTATION is legal when the VALUE fits NUMERIC(20,6).
        for amount in ("1e13", "1E+13", "1e3", "1e-6"):
            r = client.post(
                "/api/v1/crm/deals",
                json={
                    "title": f"Exponent Valid {amount}",
                    "party_id": party_id,
                    "expected_value": amount,
                    "currency": "USD",
                },
                headers=auth,
            )
            assert r.status_code == 201, (amount, r.status_code, r.text[:200])

    def test_unpaired_value_or_currency_is_422_never_silently_dropped(
        self, crm_clients, crm_tenants
    ):
        a, _b = crm_tenants
        settings = _make_settings()
        party_id = _seed_party(settings, a.tenant_id)
        client, token_a = crm_clients
        auth = _auth(token_a)
        # currency WITHOUT value: must be rejected (was 201 + null on the old
        # candidate — silent normalization).
        r = client.post(
            "/api/v1/crm/deals",
            json={"title": "CurOnly", "party_id": party_id, "currency": "USD"},
            headers=auth,
        )
        assert r.status_code == 422, (r.status_code, r.text[:200])
        # value WITHOUT currency: same canonical rejection.
        r = client.post(
            "/api/v1/crm/deals",
            json={"title": "ValOnly", "party_id": party_id, "expected_value": "10"},
            headers=auth,
        )
        assert r.status_code == 422, (r.status_code, r.text[:200])
        # Neither supplied: valid; both null.
        r = client.post(
            "/api/v1/crm/deals", json={"title": "NoValue", "party_id": party_id}, headers=auth
        )
        assert r.status_code == 201, r.text
        assert r.json()["expected_value"] is None and r.json()["currency"] is None
        # Valid pair: both persisted unchanged.
        r = client.post(
            "/api/v1/crm/deals",
            json={
                "title": "Paired",
                "party_id": party_id,
                "expected_value": "4200.500000",
                "currency": "usd",
            },
            headers=auth,
        )
        assert r.status_code == 201, r.text
        assert r.json()["expected_value"] == "4200.500000"
        assert r.json()["currency"] == "USD"


class TestGateCrmActivitySubjectStructuralIntegrity:
    """M-3 regression (DB-level, RLS-exempt migrator path): the
    ``ck_crm_activities_subject_binding`` CHECK makes invalid subject
    combinations structurally impossible — subject_type must agree with
    EXACTLY ONE non-null subject column. Proves the database constraint
    itself (not service validation) and FAILS on the pre-remediation
    candidate, whose database accepted such rows. The final case proves the
    composite tenant-scoped FKs still fire: the new CHECK did not replace or
    weaken them."""

    def test_subject_binding_check_rejects_invalid_combinations(self, crm_tenants):
        import uuid as _uuid

        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        a, b = crm_tenants
        settings = _make_settings()

        async def _seed() -> dict[str, str]:
            async with maintenance_session(settings) as session:
                party_a = str(_uuid.uuid4())
                await session.execute(
                    text(
                        "INSERT INTO parties (id, tenant_id, party_kind, person_name)"
                        " VALUES (:i, :t, 'person', 'Subject Seed A')"
                    ),
                    {"i": party_a, "t": str(a.tenant_id)},
                )
                contact_a = str(_uuid.uuid4())
                await session.execute(
                    text(
                        "INSERT INTO crm_contacts (id, tenant_id, party_id, display_name)"
                        " VALUES (:i, :t, :p, 'Subject Contact')"
                    ),
                    {"i": contact_a, "t": str(a.tenant_id), "p": party_a},
                )
                lead_a = str(_uuid.uuid4())
                await session.execute(
                    text(
                        "INSERT INTO crm_leads (id, tenant_id, display_name, status)"
                        " VALUES (:i, :t, 'Subject Lead', 'open')"
                    ),
                    {"i": lead_a, "t": str(a.tenant_id)},
                )
                deal_a = str(_uuid.uuid4())
                await session.execute(
                    text(
                        "INSERT INTO crm_deals (id, tenant_id, title, stage, status, party_id)"
                        " VALUES (:i, :t, 'Subject Deal', 'new', 'open', :p)"
                    ),
                    {"i": deal_a, "t": str(a.tenant_id), "p": party_a},
                )
                party_b = str(_uuid.uuid4())
                await session.execute(
                    text(
                        "INSERT INTO parties (id, tenant_id, party_kind, person_name)"
                        " VALUES (:i, :t, 'person', 'Subject Seed B')"
                    ),
                    {"i": party_b, "t": str(b.tenant_id)},
                )
                deal_b = str(_uuid.uuid4())
                await session.execute(
                    text(
                        "INSERT INTO crm_deals (id, tenant_id, title, stage, status, party_id)"
                        " VALUES (:i, :t, 'Foreign Deal', 'new', 'open', :p)"
                    ),
                    {"i": deal_b, "t": str(b.tenant_id), "p": party_b},
                )
                return {
                    "contact_a": contact_a,
                    "lead_a": lead_a,
                    "deal_a": deal_a,
                    "deal_b": deal_b,
                }

        ids = _run(_seed())

        async def _attempt(subject_type: str, column: str, subject_id: str, tenant) -> str:
            """Insert one activity via the migrator path; return the violated
            constraint name, or 'ok' when the insert succeeds."""
            try:
                async with maintenance_session(settings) as session:
                    await session.execute(
                        text(
                            "INSERT INTO crm_activities"
                            " (id, tenant_id, subject_type, " + column + ", kind, subject_title)"
                            " VALUES (gen_random_uuid(), :tid, :stype, :sid, 'note', 'M3 probe')"
                        ),
                        {"tid": str(tenant.tenant_id), "stype": subject_type, "sid": subject_id},
                    )
            except Exception as exc:
                message = str(exc)
                for constraint in (
                    "ck_crm_activities_subject_binding",
                    "ck_crm_activities_subject_type",
                    "fk_crm_activities_deal",
                    "fk_crm_activities_contact",
                    "fk_crm_activities_lead",
                ):
                    if constraint in message:
                        return constraint
                return f"other-error: {message[:100]}"
            return "ok"

        # Type/column DISAGREEMENT: every mismatch must hit the binding CHECK.
        mismatches = (
            ("deal", "subject_lead_id", ids["lead_a"]),
            ("deal", "subject_contact_id", ids["contact_a"]),
            ("contact", "subject_deal_id", ids["deal_a"]),
            ("contact", "subject_lead_id", ids["lead_a"]),
            ("lead", "subject_deal_id", ids["deal_a"]),
            ("lead", "subject_contact_id", ids["contact_a"]),
        )
        for stype, col, sid in mismatches:
            outcome = _run(_attempt(stype, col, sid, a))
            assert outcome == "ck_crm_activities_subject_binding", (stype, col, outcome)

        # >1 subject columns non-null: rejected by the same CHECK.
        async def _two_columns() -> str:
            try:
                async with maintenance_session(settings) as session:
                    await session.execute(
                        text(
                            "INSERT INTO crm_activities"
                            " (id, tenant_id, subject_type, subject_deal_id, subject_lead_id,"
                            " kind, subject_title)"
                            " VALUES (gen_random_uuid(), :tid, 'deal', :d, :l, 'note', 'M3 probe')"
                        ),
                        {"tid": str(a.tenant_id), "d": ids["deal_a"], "l": ids["lead_a"]},
                    )
            except Exception as exc:
                assert "ck_crm_activities_subject_binding" in str(exc), str(exc)[:120]
                return "rejected"
            return "accepted"

        assert _run(_two_columns()) == "rejected"

        # ALL subject columns NULL: rejected — no subjectless activity.
        async def _all_null() -> str:
            try:
                async with maintenance_session(settings) as session:
                    await session.execute(
                        text(
                            "INSERT INTO crm_activities"
                            " (id, tenant_id, subject_type, kind, subject_title)"
                            " VALUES (gen_random_uuid(), :tid, 'deal', 'note', 'M3 probe')"
                        ),
                        {"tid": str(a.tenant_id)},
                    )
            except Exception as exc:
                assert "ck_crm_activities_subject_binding" in str(exc), str(exc)[:120]
                return "rejected"
            return "accepted"

        assert _run(_all_null()) == "rejected"

        # Each of the 3 correct mappings: accepted (then cleaned up).
        created: list[str] = []

        async def _valid(stype: str, col: str, sid: str) -> None:
            async with maintenance_session(settings) as session:
                row = (
                    await session.execute(
                        text(
                            "INSERT INTO crm_activities"
                            " (id, tenant_id, subject_type, " + col + ", kind, subject_title)"
                            " VALUES (gen_random_uuid(), :tid, :stype, :sid, 'note', 'M3 valid')"
                            " RETURNING id"
                        ),
                        {"tid": str(a.tenant_id), "stype": stype, "sid": sid},
                    )
                ).first()
                assert row is not None
                created.append(str(row[0]))

        _run(_valid("deal", "subject_deal_id", ids["deal_a"]))
        _run(_valid("contact", "subject_contact_id", ids["contact_a"]))
        _run(_valid("lead", "subject_lead_id", ids["lead_a"]))
        assert len(created) == 3

        async def _cleanup() -> None:
            async with maintenance_session(settings) as session:
                await session.execute(
                    text("DELETE FROM crm_activities WHERE id = ANY(:ids)"),
                    {"ids": created},
                )

        _run(_cleanup())

        # Cross-tenant subject of the CORRECT type: still structurally
        # impossible — the composite FK fires independently of the new CHECK.
        outcome = _run(_attempt("deal", "subject_deal_id", ids["deal_b"], a))
        assert outcome == "fk_crm_activities_deal", outcome


class TestGateCrmMigrationPaths:
    """Both upgrade paths proven against real PostgreSQL (§17)."""

    def test_single_alembic_head(self):
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        from corebase_core.migrations.runner import _MIGRATIONS_DIR

        cfg = Config()
        cfg.set_main_option("script_location", str(_MIGRATIONS_DIR))
        script = ScriptDirectory.from_config(cfg)
        heads = script.get_heads()
        # Head-aware regression update (Phase 8, per the Phase 3/4/5/6/7 precedent):
        # the chain stays LINEAR with exactly one head — Helpdesk's 0011 was
        # the Phase 7 head; Phase 8 appended 0012_phase8_accounting_core on top of it.
        assert heads == ["0041_fleet_service_cost"], heads

    def test_phase2_stamp_then_upgrade_to_head(self, pg_cluster, tenant_db):
        """The incremental path: a database at the Phase 2 head (0006)
        upgrades cleanly to the Phase 3 head."""
        import tempfile
        from pathlib import Path

        from alembic import command
        from alembic.script import ScriptDirectory

        from corebase_core.migrations.runner import _MIGRATIONS_DIR

        dbname = f"corebase_p2path_{uuid.uuid4().hex[:8]}"
        pg_cluster.psql(f"CREATE DATABASE {dbname}")
        pg_cluster.psql(f"GRANT CONNECT ON DATABASE {dbname} TO corebase_app, corebase_migrator")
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
            command.upgrade(cfg, "0006_phase2_business_foundation")
            command.upgrade(cfg, "head")
            script = ScriptDirectory.from_config(cfg)
            # 0006 -> 0007 (CRM) -> 0008 (Sales) -> 0009 (Purchase) ->
            # 0010 (Inventory) -> 0011 (Helpdesk) -> 0012 (Accounting): the populated
            # Phase 2 database upgrades cleanly through all business-module phases.
            # Head-aware regression update (Phase 8, per the Phase 3/4/5/6/7 precedent).
            assert script.get_heads() == ["0041_fleet_service_cost"]
        finally:
            Path(ini).unlink(missing_ok=True)


class TestGateCrmAudit:
    """CRM mutations write audit events through the ONE AuditService."""

    def test_lead_mutations_are_audited(self, crm_clients, crm_tenants):
        from sqlalchemy import text

        from corebase_core.db import tenant_session

        a, _b = crm_tenants
        settings = _make_settings()
        client, token_a = crm_clients
        auth = _auth(token_a)
        r = client.post("/api/v1/crm/leads", json={"display_name": "Audited Lead"}, headers=auth)
        assert r.status_code == 201, r.text

        async def _actions() -> list[str]:
            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT action FROM audit_log"
                            " WHERE action LIKE 'corebase.crm.%'"
                            " ORDER BY occurred_at ASC"
                        )
                    )
                ).all()
                return [str(r0[0]) for r0 in rows]

        actions = _run(_actions())
        assert "corebase.crm.lead_created" in actions


class TestGateCrmCustomerFilters:
    def test_summary_is_permission_scoped(self, crm_clients, crm_tenants):
        from pg_test_harness.tests.conftest import login_token, seed_user

        client, token = crm_clients
        a, _b = crm_tenants
        summary = client.get("/api/v1/crm/summary", headers=_auth(token))
        assert summary.status_code == 200, summary.text
        email, password = f"{uuid.uuid4()}@example.test", str(uuid.uuid4())
        seed_user(
            a.tenant_id,
            email=email,
            password=password,
            display_name="Contacts reader",
            permissions=("corebase.crm.contact.read",),
        )
        limited = login_token(client, a.slug, email, password)
        response = client.get("/api/v1/crm/summary", headers=_auth(limited))
        assert response.status_code == 200, response.text
        assert response.json()["contacts"] == summary.json()["contacts"]
        assert response.json()["total_deals"] is None
        assert response.json()["pipeline"] == []

    def test_search_reaches_later_records_and_treats_wildcards_literally(
        self, crm_clients, crm_tenants
    ):
        from sqlalchemy import text

        from corebase_core.db import maintenance_session

        client, token = crm_clients
        a, b = crm_tenants
        settings = _make_settings()
        own = _seed_party(settings, a.tenant_id)
        foreign = _seed_party(settings, b.tenant_id)
        marker = f"Needle%_{uuid.uuid4().hex}"
        wanted = str(uuid.uuid4())

        async def seed():
            async with maintenance_session(settings) as session:
                for index in range(55):
                    await session.execute(
                        text(
                            "INSERT INTO crm_contacts (id, tenant_id, party_id, display_name)"
                            " VALUES (:id, :tenant, :party, :name)"
                        ),
                        {
                            "id": str(uuid.uuid4()),
                            "tenant": str(a.tenant_id),
                            "party": own,
                            "name": f"Earlier {index}",
                        },
                    )
                for tid, party, cid in (
                    (a.tenant_id, own, wanted),
                    (b.tenant_id, foreign, str(uuid.uuid4())),
                ):
                    await session.execute(
                        text(
                            "INSERT INTO crm_contacts (id, tenant_id, party_id, display_name)"
                            " VALUES (:id, :tenant, :party, :name)"
                        ),
                        {"id": cid, "tenant": str(tid), "party": party, "name": marker},
                    )

        _run(seed())
        assert client.get("/api/v1/crm/summary", headers=_auth(token)).json()["contacts"] >= 56
        auth = _auth(token)
        found = client.get(
            "/api/v1/crm/contacts",
            params={"q": marker.lower(), "active": True, "newest": True, "limit": 1},
            headers=auth,
        )
        assert found.status_code == 200, found.text
        assert [r["id"] for r in found.json()] == [wanted]
        assert (
            client.get(
                "/api/v1/crm/contacts", params={"q": marker, "offset": 1}, headers=auth
            ).json()
            == []
        )
        assert (
            client.get("/api/v1/crm/contacts", params={"q": "' OR 1=1 --"}, headers=auth).json()
            == []
        )
        assert (
            client.get(
                "/api/v1/crm/contacts", params={"q": marker, "active": False}, headers=auth
            ).json()
            == []
        )
        assert (
            client.get("/api/v1/crm/contacts", params={"q": "x" * 201}, headers=auth).status_code
            == 422
        )

    def test_customer_filters_are_exact_paginated_and_tenant_scoped(self, crm_clients, crm_tenants):
        client, token = crm_clients
        a, b = crm_tenants
        settings = _make_settings()
        own = _seed_party(settings, a.tenant_id)
        other = _seed_party(settings, a.tenant_id)
        foreign = _seed_party(settings, b.tenant_id)
        auth = _auth(token)
        contact = client.post(
            "/api/v1/crm/contacts",
            json={"party_id": other, "account_party_id": own, "display_name": "Related person"},
            headers=auth,
        )
        assert contact.status_code == 201, contact.text
        deal = client.post(
            "/api/v1/crm/deals", json={"party_id": own, "title": "Related deal"}, headers=auth
        )
        assert deal.status_code == 201, deal.text
        search = client.get(
            "/api/v1/crm/deals",
            params={"q": "RELATED DEAL", "party_id": own, "status": "open", "stage": "new"},
            headers=auth,
        )
        assert search.status_code == 200, search.text
        assert [r["id"] for r in search.json()] == [deal.json()["id"]]
        assert (
            client.get(
                "/api/v1/crm/deals", params={"party_id": own, "status": "won"}, headers=auth
            ).json()
            == []
        )
        assert (
            client.get("/api/v1/crm/deals", params={"status": "invalid"}, headers=auth).status_code
            == 422
        )
        for route, parameter, expected in (
            ("contacts", "related_party_id", contact.json()["id"]),
            ("deals", "party_id", deal.json()["id"]),
        ):
            result = client.get(f"/api/v1/crm/{route}?{parameter}={own}&limit=1", headers=auth)
            assert result.status_code == 200, result.text
            assert [r["id"] for r in result.json()] == [expected]
            assert (
                client.get(
                    f"/api/v1/crm/{route}?{parameter}={own}&limit=1&offset=1", headers=auth
                ).json()
                == []
            )
            for missing in (foreign, str(uuid.uuid4())):
                response = client.get(f"/api/v1/crm/{route}?{parameter}={missing}", headers=auth)
                assert response.status_code == 200, response.text
                assert response.json() == []
            assert (
                client.get(f"/api/v1/crm/{route}?{parameter}=invalid", headers=auth).status_code
                == 422
            )
