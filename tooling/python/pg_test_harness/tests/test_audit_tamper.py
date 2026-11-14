"""TQ-1 — AUDIT STORED-DATA TAMPER DETECTION on REAL PostgreSQL.

Permanent product regression for the property the product suite previously
lacked: ``verify_chain`` returns FAILURE for tampered STORED audit data.

How tampering is performed (authorized test-only maintenance path):
the append-only trigger (audit_log_no_update_delete) blocks UPDATE/DELETE for
every role — that defense is NEVER weakened. The ephemeral test cluster's
superuser psql path is used ONCE per tamper to set
``session_replication_role = replica`` for its own short-lived session, which
suppresses ORIGIN triggers for that session only. No grant is changed, no
trigger is dropped or disabled, no production permission is widened, and the
runtime role's inability to touch stored rows is re-proven as a negative
control in the same suite.

Proven here on the REAL migration chain + REAL AuditService:
- a freshly built chain verifies OK;
- modifying digest-relevant stored content (action / context / actor / id)
  makes verify_chain fail and report the first broken entry;
- breaking the chain RELATIONSHIP (overwriting a later entry's
  prev_chain_hash / chain_hash) makes verification fail from that point;
- deleting a chained row (also trigger-suppressed) breaks the chain;
- the runtime role STILL cannot UPDATE or DELETE audit rows (defense intact);
- the trigger object still exists after every tamper (no residual weakening).
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from pg_test_harness import PG_BIN, run

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)


def _dsn() -> str:
    import os

    return os.environ["COREBASE_DATABASE_URL"]


def _migrator_dsn() -> str:
    import os

    return os.environ["COREBASE_DATABASE_MIGRATOR_URL"]


@pytest.fixture(scope="module")
def tamper_env(pg_cluster: Any, tenant_db: Any, api_env: dict[str, str]):
    """Cluster + env for tamper tests. Each TEST provisions its OWN tenant:
    tampers permanently corrupt a tenant's chain, so a shared tenant would
    make later assertions meaningless (false-green risk)."""
    import os

    old = os.environ.get("COREBASE_TEST_DBNAME")
    os.environ["COREBASE_TEST_DBNAME"] = tenant_db.dbname
    yield {"cluster": pg_cluster}
    if old is None:
        os.environ.pop("COREBASE_TEST_DBNAME", None)
    else:
        os.environ["COREBASE_TEST_DBNAME"] = old


def _fresh_tenant() -> Any:
    from pg_test_harness.tests.conftest import provision_account

    return provision_account(f"tamper-{uuid.uuid4().hex[:6]}")


def _build_chain(tenant_id: Any, events: int = 4) -> list[str]:
    """Record N chained (security-sensitive) events via the REAL choke point."""
    from corebase_core.audit import AuditService
    from corebase_core.db import tenant_session
    from corebase_core.settings import Settings

    async def _build() -> list[str]:
        settings = Settings(database_url=_dsn(), database_migrator_url=_migrator_dsn(), env="test")
        ids: list[str] = []
        async with tenant_session(settings, tenant_id) as session:
            audit = AuditService(session)
            for i in range(events):
                rec = await audit.record(
                    tenant_id=tenant_id,
                    actor_type="user",
                    actor_id=f"actor-{i}",
                    action="corebase.audit.login_succeeded",
                    resource_type="session",
                    context={"seq": i},
                )
                ids.append(str(rec.id))
        return ids

    return run(_build())


def _verify(tenant_id: Any) -> tuple[bool, str | None]:
    from corebase_core.audit import verify_chain
    from corebase_core.db import tenant_session
    from corebase_core.settings import Settings

    async def _verify_inner() -> tuple[bool, str | None]:
        settings = Settings(database_url=_dsn(), database_migrator_url=_migrator_dsn(), env="test")
        async with tenant_session(settings, tenant_id, commit=False) as session:
            return await verify_chain(session, tenant_id)

    return run(_verify_inner())


def _tamper_via_superuser(cluster: Any, sql: str) -> None:
    """The ONE authorized tamper path: ephemeral-cluster superuser psql.

    ``session_replication_role = replica`` applies to THAT psql session only;
    it suppresses ORIGIN triggers so the BEFORE UPDATE/DELETE trigger does not
    fire. Nothing about the schema, grants, or trigger state is changed.
    """
    import os

    cluster.psql(
        "BEGIN; SET session_replication_role = replica; " + sql + "; COMMIT;",
        db=os.environ["COREBASE_TEST_DBNAME"],
    )


def _trigger_exists(cluster: Any) -> bool:
    import os
    import re

    out = cluster.psql(
        "SELECT COUNT(*) FROM pg_trigger WHERE tgname = 'audit_log_no_update_delete'"
        " AND NOT tgisinternal",
        db=os.environ["COREBASE_TEST_DBNAME"],
    )
    match = re.search(r"^\s+(\d+)\s*$", out, re.MULTILINE)
    return bool(match and match.group(1) == "1")


class TestAuditStoredDataTamperDetection:
    def test_fresh_chain_verifies_ok(self, tamper_env):
        tenant = _fresh_tenant()
        _build_chain(tenant.tenant_id, events=3)
        ok, broken = _verify(tenant.tenant_id)
        assert ok, broken
        assert broken is None

    def test_modified_action_breaks_chain(self, tamper_env):
        cluster, tenant = tamper_env["cluster"], _fresh_tenant()
        ids = _build_chain(tenant.tenant_id, events=3)
        _tamper_via_superuser(
            cluster,
            f"UPDATE audit_log SET action = 'corebase.audit.login_FAILED' WHERE id = '{ids[1]}'",
        )
        ok, broken = _verify(tenant.tenant_id)
        assert not ok, "modified digest-relevant content must break the chain"
        assert broken is not None

    def test_modified_context_breaks_chain(self, tamper_env):
        cluster, tenant = tamper_env["cluster"], _fresh_tenant()
        ids = _build_chain(tenant.tenant_id, events=3)
        _tamper_via_superuser(
            cluster,
            f"UPDATE audit_log SET context = CAST('{{\"seq\":999}}' AS jsonb)"
            f" WHERE id = '{ids[0]}'",
        )
        ok, broken = _verify(tenant.tenant_id)
        assert not ok, "modified payload/context must break the chain"
        assert broken is not None

    def test_modified_actor_breaks_chain(self, tamper_env):
        cluster, tenant = tamper_env["cluster"], _fresh_tenant()
        ids = _build_chain(tenant.tenant_id, events=3)
        _tamper_via_superuser(
            cluster, f"UPDATE audit_log SET actor_id = 'forged' WHERE id = '{ids[2]}'"
        )
        ok, _broken = _verify(tenant.tenant_id)
        assert not ok, "modified actor attribution must break the chain"

    def test_broken_chain_relationship_fails_from_that_point(self, tamper_env):
        """Overwrite entry N's chain_hash: entry N+1's prev_chain_hash no
        longer matches — the chain is broken from N+1 onward."""
        cluster, tenant = tamper_env["cluster"], _fresh_tenant()
        ids = _build_chain(tenant.tenant_id, events=4)
        forged = "f" * 64
        _tamper_via_superuser(
            cluster, f"UPDATE audit_log SET chain_hash = '{forged}' WHERE id = '{ids[1]}'"
        )
        ok, broken = _verify(tenant.tenant_id)
        assert not ok, "forged link must break the chain"
        # verify_chain reports the FIRST entry whose stored digest no longer
        # matches its recomputed content — the forged row itself (its stored
        # chain_hash 'f'*64 cannot be reproduced from its content).
        assert broken == ids[1], (broken, ids)

    def test_overwritten_prev_hash_breaks_chain(self, tamper_env):
        cluster, tenant = tamper_env["cluster"], _fresh_tenant()
        ids = _build_chain(tenant.tenant_id, events=3)
        _tamper_via_superuser(
            cluster,
            f"UPDATE audit_log SET prev_chain_hash = '{'a' * 64}' WHERE id = '{ids[1]}'",
        )
        ok, _broken = _verify(tenant.tenant_id)
        assert not ok, "rewired chain relationship must be detected"

    def test_deleted_chained_row_breaks_chain(self, tamper_env):
        cluster, tenant = tamper_env["cluster"], _fresh_tenant()
        ids = _build_chain(tenant.tenant_id, events=3)
        _tamper_via_superuser(cluster, f"DELETE FROM audit_log WHERE id = '{ids[1]}'")
        ok, _broken = _verify(tenant.tenant_id)
        assert not ok, "removed chain entry must break the successor's link"

    def test_runtime_role_still_cannot_tamper(self, tamper_env):
        """Negative control: the append-only defenses are UNCHANGED — the
        runtime role still cannot UPDATE or DELETE stored audit rows."""
        import pytest as _pytest
        from sqlalchemy import text

        from corebase_core.db import tenant_session
        from corebase_core.settings import Settings

        tenant = _fresh_tenant()
        ids = _build_chain(tenant.tenant_id, events=2)

        async def _attacks() -> None:
            settings = Settings(
                database_url=_dsn(), database_migrator_url=_migrator_dsn(), env="test"
            )
            async with tenant_session(settings, tenant.tenant_id, commit=False) as session:
                row = (await session.execute(text("SELECT 1"))).first()
                assert row is not None
                with _pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text("UPDATE audit_log SET action = 'tampered' WHERE id = :i"),
                        {"i": ids[0]},
                    )
                assert "permission denied" in str(excinfo.value).lower() or (
                    "append-only" in str(excinfo.value).lower()
                )
                await session.rollback()
                with _pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text("DELETE FROM audit_log WHERE id = :i"), {"i": ids[0]}
                    )
                assert "permission denied" in str(excinfo.value).lower() or (
                    "append-only" in str(excinfo.value).lower()
                )
                await session.rollback()

        run(_attacks())
        # And the trigger still exists — nothing was weakened by the tampers.
        assert _trigger_exists(tamper_env["cluster"])

    def test_unrelated_tenant_chain_unaffected_by_tamper(self, tamper_env):
        """Tampering tenant A's stored row cannot corrupt tenant B's chain
        (per-tenant chains are independent)."""
        cluster = tamper_env["cluster"]
        tenant_a, tenant_b = _fresh_tenant(), _fresh_tenant()
        _build_chain(tenant_a.tenant_id, events=2)
        _build_chain(tenant_b.tenant_id, events=2)
        ids_a = _build_chain(tenant_a.tenant_id, events=1)
        _tamper_via_superuser(
            cluster, f"UPDATE audit_log SET actor_id = 'forged' WHERE id = '{ids_a[0]}'"
        )
        ok_a, _ = _verify(tenant_a.tenant_id)
        assert not ok_a
        ok_b, broken_b = _verify(tenant_b.tenant_id)
        assert ok_b, broken_b
