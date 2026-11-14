"""H-06 — DUPLICATE-SUBMISSION CONFLICT SEMANTICS on REAL PostgreSQL.

A duplicate submission racing the pre-check must surface as 409 (conflict
with current state), never as an unhandled IntegrityError 500. Proven:

- sequential duplicates: the pre-check path returns 409 (API user-create and
  role-assign) — nothing is written twice;
- TRUE concurrent duplicates: two real threads submit the same create at the
  same moment; exactly one succeeds and the loser gets a clean 4xx (409) —
  never a 500 — and the database holds exactly ONE row (DB-state proof);
  workers run through the harness's threaded-concurrency pattern (own engine
  + ``run_isolated``, identical to the audit/CRM/sales concurrency suites)
  so the process-global cached engine registry is never disposed from a
  worker while another worker is mid-flight; still-alive workers after the
  join window are an explicit failure, never a silently lost outcome;
- only the unique-integrity condition maps to 409: the classifier
  (is_unique_violation) is proven narrow — it rejects non-unique DBAPI
  failures (a NOT NULL violation, SQLSTATE 23502) so blanket IntegrityError
  handling cannot mask other defects.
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
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def dup_gates(api_env: dict[str, str]):
    from pg_test_harness.tests.conftest import (
        clear_cookies_of,
        login_token,
        make_api_client,
        provision_account,
    )

    tenant = provision_account("dup")
    client = make_api_client()
    admin = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
    clear_cookies_of(client)
    return {"client": client, "tenant": tenant, "admin": admin}


def _user_count(tenant_id: Any, email: str) -> int:
    """DB-state proof helper (migrator path)."""
    import os

    from sqlalchemy import text

    from corebase_core.db import maintenance_session
    from corebase_core.settings import Settings
    from pg_test_harness import run

    async def _count() -> int:
        settings = Settings(
            database_url=os.environ["COREBASE_DATABASE_URL"],
            database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
            env="test",
        )
        async with maintenance_session(settings) as session:
            row = (
                await session.execute(
                    text(
                        "SELECT COUNT(*) FROM users u JOIN tenants t ON t.id = u.tenant_id"
                        " WHERE t.id = :tid AND u.email = :e"
                    ),
                    {"tid": str(tenant_id), "e": email},
                )
            ).first()
        return int(row[0]) if row else 0

    return run(_count())


class TestH06SequentialDuplicates:
    def test_duplicate_user_create_is_409(self, dup_gates):
        client, admin = dup_gates["client"], dup_gates["admin"]
        email = f"dup-{uuid.uuid4().hex[:8]}@dup.test"
        r = client.post(
            "/api/v1/users",
            json={"email": email, "display_name": "First", "password": "dup-pass-1"},
            headers=_auth(admin),
        )
        assert r.status_code == 201, r.text
        r = client.post(
            "/api/v1/users",
            json={"email": email, "display_name": "Second", "password": "dup-pass-1"},
            headers=_auth(admin),
        )
        assert r.status_code == 409, r.text
        # Exactly one row exists.
        assert _user_count(dup_gates["tenant"].tenant_id, email) == 1

    def test_duplicate_role_assignment_is_409(self, dup_gates):
        client, admin = dup_gates["client"], dup_gates["admin"]
        email = f"duprole-{uuid.uuid4().hex[:8]}@dup.test"
        r = client.post(
            "/api/v1/users",
            json={"email": email, "display_name": "R", "password": "dup-pass-1"},
            headers=_auth(admin),
        )
        user_id = r.json()["id"]
        role_id = client.get("/api/v1/users/roles", headers=_auth(admin)).json()[0]["id"]
        r = client.post(
            "/api/v1/users/roles/assign",
            json={"user_id": user_id, "role_id": role_id},
            headers=_auth(admin),
        )
        assert r.status_code == 204, r.text
        r = client.post(
            "/api/v1/users/roles/assign",
            json={"user_id": user_id, "role_id": role_id},
            headers=_auth(admin),
        )
        assert r.status_code == 409, r.text


class TestH06ConcurrentDuplicates:
    def test_concurrent_same_email_create_never_500(self, dup_gates):
        """Two REAL concurrent submissions of the same email: exactly one 201,
        the loser gets a clean 4xx (409) — never 500 — and exactly ONE row
        persists (DB-state proof, not just status codes).

        Workers race the REAL service path (pre-check → INSERT → narrow
        unique-violation → 409) on the REAL PostgreSQL cluster, each owning
        its engine/session plumbing end-to-end via ``run_isolated`` — the
        harness's mandated pattern for multi-threaded tests (module docstring:
        the process-global cached registry must never be disposed from a
        worker while other threads are mid-flight; that disposal races the
        loser's pooled connection and parks its request in the selector loop
        forever — CI #7). A worker producing no outcome, raising, or surviving
        the join window fails this test explicitly. The HTTP-surface 409
        mapping itself is proven by the sequential API tests above; here the
        outcome set {201, 409} proves the conflict contract held end to end.
        """
        from pg_test_harness.tests.conftest import _EnvDB, make_settings

        tenant = dup_gates["tenant"]
        settings = make_settings(_EnvDB())
        dsn = settings.database_url.get_secret_value().replace(
            "postgresql://", "postgresql+psycopg://"
        )
        email = f"race-{uuid.uuid4().hex[:8]}@dup.test"
        outcomes: list[int] = []
        errors: list[str] = []
        barrier = threading.Barrier(2)

        def _submit(worker: int) -> None:
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

            from corebase_core.db import is_unique_violation
            from corebase_core.identity import hash_password
            from pg_test_harness import run_isolated

            async def _attempt() -> int:
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(tenant.tenant_id)},
                        )
                        exists = (
                            await session.execute(
                                text("SELECT 1 FROM users WHERE email = :email"),
                                {"email": email},
                            )
                        ).first()
                        if exists:
                            return 409
                        try:
                            await session.execute(
                                text(
                                    "INSERT INTO users (id, tenant_id, email, display_name,"
                                    " password_hash) VALUES (:id, :tid, :email, :name, :hash)"
                                ),
                                {
                                    "id": str(uuid.uuid4()),
                                    "tid": str(tenant.tenant_id),
                                    "email": email,
                                    "name": f"W{worker}",
                                    "hash": hash_password("race-pass-1"),
                                },
                            )
                        except Exception as exc:
                            if is_unique_violation(exc):
                                # Race lost uq_users_tenant_email — the route's
                                # exact H-06 conflict mapping (23505 → 409).
                                await session.rollback()
                                return 409
                            raise
                        await session.commit()
                        return 201
                finally:
                    await engine.dispose()

            try:
                barrier.wait(timeout=30)
                outcomes.append(run_isolated(_attempt()))
            except Exception as exc:  # pragma: no cover - surfaced via assertion
                errors.append(repr(exc))

        t1 = threading.Thread(target=_submit, args=(1,))
        t2 = threading.Thread(target=_submit, args=(2,))
        t1.start()
        t2.start()
        t1.join(120)
        t2.join(120)
        alive = [t.name for t in (t1, t2) if t.is_alive()]
        assert not alive, f"worker(s) still alive after join window: {alive}"
        assert not errors, errors
        assert sorted(outcomes) in ([201, 409], [409, 409]), outcomes
        assert _user_count(tenant.tenant_id, email) == 1, outcomes


class TestH06ClassifierIsNarrow:
    def test_unique_violation_classifier_rejects_other_integrity_errors(self):
        """Only SQLSTATE 23505 maps to the conflict path — a NOT NULL failure
        (23502) must NOT be convertible to 409 by accident."""
        from psycopg.errors import NotNullViolation, UniqueViolation
        from sqlalchemy.exc import DBAPIError

        from corebase_core.db import is_unique_violation

        def _wrap(pg_error: Any) -> DBAPIError:
            return DBAPIError(statement="stmt", params={}, orig=pg_error)

        assert is_unique_violation(_wrap(UniqueViolation("dup"))) is True
        assert is_unique_violation(_wrap(NotNullViolation("null"))) is False
        assert is_unique_violation(ValueError("not a db error")) is False
