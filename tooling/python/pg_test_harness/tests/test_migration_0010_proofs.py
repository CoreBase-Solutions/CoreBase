"""Migration 0010 proofs (§24): empty→head, exact-0009→0010, and
populated-0009→0010 (pre-existing data must survive). Uses the REAL Alembic
chain on ephemeral databases via the PROGRAMMATIC runner (the same
``Config.attributes["corebase_migrator_url"]`` mechanism
``corebase_core.migrations.runner.run_migrations`` uses — the CLI ``-x``
flag is not read by this chain's env.py); forward-only downgrade raises.

Also pins historical migration integrity: the committed 0001-0009 files are
byte-identical to their committed blobs (a violated chain is a CRITICAL
finding), and the chain has exactly one head.

The exact-0009→0010 proof does NOT mutate the filesystem (no hiding files):
Alembic natively upgrades to an INTERMEDIATE revision, so a database is
brought to exactly 0009, populated through the REAL bootstrap, then stepped
to head — the faithful pre-Phase-6-deployment upgrade path.
"""

from __future__ import annotations

import hashlib
import subprocess
import uuid
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed - real-PostgreSQL gate cannot run",
)

_REPO_ROOT = Path(__file__).resolve().parents[4]
_MIGRATIONS_DIR = _REPO_ROOT / "packages" / "python" / "corebase_core" / "migrations"

_REVISION_0009 = "0009_phase5_purchase"
# Alembic's alembic_version.version_num is varchar(32): revision ids MUST
# stay ≤ 32 characters (the recovered candidate's 33-char id could never be
# recorded — the chain could not advance; caught by the first real-PG run).
_REVISION_0010 = "0010_phase6_inventory"
_REVISION_HEAD = "0041_fleet_service_cost"


def _alembic_cfg(url: str) -> Config:
    """Programmatic Alembic config honoring the chain's migrator-URL contract."""
    cfg = Config()
    cfg.set_main_option("script_location", _MIGRATIONS_DIR.as_posix())
    cfg.attributes["corebase_migrator_url"] = url
    return cfg


def _heads(url: str) -> list[str]:
    """The chain's head revisions via the ScriptDirectory (programmatic)."""
    script = ScriptDirectory.from_config(_alembic_cfg(url))
    return list(script.get_heads())


def _psql_value(db: Any, sql: str) -> str:
    """A single-cell psql result (the value line above the '(1 row)' footer)."""
    out = db.cluster.psql(sql, db=db.dbname)
    lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
    assert lines and lines[-1].startswith("("), out  # the row-count footer
    return lines[-2]


def _version_rows(db: Any) -> list[str]:
    """The alembic_version rows (single row ⇔ single head applied)."""
    out = db.cluster.psql("SELECT version_num FROM alembic_version;", db=db.dbname)
    lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
    # psql adds a header, a dashed rule, and a '(1 row)' footer — keep the
    # revision rows between them.
    return [
        ln
        for ln in lines
        if not ln.startswith("-") and "version_num" not in ln and not ln.startswith("(")
    ]  # type: ignore[return-value]


class _DSNPair:
    """TenantDatabaseSpec-shaped shim for provisioning against a raw DSN pair."""

    def __init__(self, app_dsn: str, migrator_dsn: str) -> None:
        self.app_dsn = app_dsn
        self.migrator_dsn = migrator_dsn


def _create_db_with_roles(cluster: Any, dbname: str) -> _DSNPair:
    """Create a database + the two runtime roles (mirrors
    TenantDatabase.create's role posture) WITHOUT running migrations —
    the caller controls which revision the chain reaches."""
    cluster.psql(f"CREATE DATABASE {dbname}")
    cluster.psql(
        "DO $$ BEGIN"
        " IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'corebase_app') THEN"
        " CREATE ROLE corebase_app LOGIN PASSWORD 'corebase_dev';"
        " ELSE ALTER ROLE corebase_app WITH LOGIN PASSWORD 'corebase_dev';"
        " END IF; END $$"
    )
    cluster.psql(
        "DO $$ BEGIN"
        " IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'corebase_migrator') THEN"
        " CREATE ROLE corebase_migrator LOGIN PASSWORD 'corebase_dev' BYPASSRLS;"
        " ELSE ALTER ROLE corebase_migrator WITH LOGIN PASSWORD 'corebase_dev' BYPASSRLS;"
        " END IF; END $$"
    )
    cluster.psql("ALTER ROLE corebase_app NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
    cluster.psql(f"GRANT CONNECT ON DATABASE {dbname} TO corebase_app, corebase_migrator")
    cluster.psql(f"GRANT CREATE ON DATABASE {dbname} TO corebase_migrator")
    cluster.psql("GRANT USAGE, CREATE ON SCHEMA public TO corebase_migrator", db=dbname)
    return _DSNPair(
        app_dsn=f"postgresql://corebase_app:corebase_dev@127.0.0.1:{cluster.port}/{dbname}",
        migrator_dsn=(
            f"postgresql://corebase_migrator:corebase_dev@127.0.0.1:{cluster.port}/{dbname}"
        ),
    )


class _DBShim:
    """The psql-facing slice of TenantDatabase (cluster + dbname)."""

    def __init__(self, cluster: Any, dbname: str) -> None:
        self.cluster = cluster
        self.dbname = dbname


def _provision_into(db: _DSNPair) -> str:
    """Provision a tenant through the REAL bootstrap (returns the tenant id)."""
    from pg_test_harness import provision_tenant_in_database

    suffix = uuid.uuid4().hex[:8]
    tenant_id = provision_tenant_in_database(
        db,
        name=f"Migration Proof {suffix}",
        slug=f"migproof-{suffix}",
        admin_email=f"admin-{suffix}@migproof.test",
        admin_password="correct-horse-1",
    )
    return str(tenant_id)


class TestGateMigration0010:
    def test_fresh_database_upgrades_to_single_head(self, pg_cluster):
        """empty DB → head: the full chain applies and EXACTLY ONE head row
        exists (linear chain, no branching)."""
        from pg_test_harness import TenantDatabase

        db = TenantDatabase.create(pg_cluster, f"gate_mig_empty_{uuid.uuid4().hex[:8]}")
        rows = _version_rows(db)
        assert rows == [_REVISION_HEAD], rows
        # The chain has EXACTLY ONE head (linear, no branching).
        assert _heads(db.migrator_dsn) == [_REVISION_HEAD]

    def test_exact_0009_database_upgrades_to_new_head(self, pg_cluster):
        """exact-0009 DB → 0010: a database at EXACTLY the committed Phase 5
        head steps forward to the new head (the pre-Phase-6 deployment
        upgrade path — no filesystem mutation, Alembic targets the
        intermediate revision natively)."""
        dbname = f"gate_mig_0009_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0009)
        assert _version_rows(db) == [_REVISION_0009]

        # The Phase 5 head has NO Phase 6 tables.
        assert (
            _psql_value(db, "SELECT to_regclass('public.inventory_stock_ledger') IS NULL;") == "t"
        )

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0010)
        assert _version_rows(db) == [_REVISION_0010]
        assert (
            _psql_value(db, "SELECT to_regclass('public.inventory_stock_ledger') IS NOT NULL;")
            == "t"
        )

    def test_populated_0009_data_survives_upgrade(self, pg_cluster):
        """Populate a database at 0009 through the REAL bootstrap, then step
        0009 → 0010: pre-existing platform/business data MUST survive and the
        additive branches-UNIQUE lands non-destructively."""
        dbname = f"gate_mig_pop_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0009)

        # Populate at 0009: REAL tenant bootstrap + org structure + a document
        # number series (Foundation artifacts that predate Phase 6).
        tenant_id = _provision_into(pair)
        company_id = str(uuid.uuid4())
        branch_id = str(uuid.uuid4())
        pg_cluster.psql(
            "INSERT INTO companies (id, tenant_id, name)"
            f" VALUES ('{company_id}', '{tenant_id}', 'Inv Co 0009');",
            db=dbname,
        )
        pg_cluster.psql(
            "INSERT INTO branches (id, tenant_id, company_id, name)"
            f" VALUES ('{branch_id}', '{tenant_id}', '{company_id}', 'HQ 0009');",
            db=dbname,
        )

        # Step to the 0010 revision.
        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0010)
        assert _version_rows(db) == [_REVISION_0010]

        # Pre-existing data survives.
        assert _psql_value(db, f"SELECT count(*) FROM tenants WHERE id = '{tenant_id}';") == "1"
        # (``modules``/``approvals``/``event_outbox`` are empty until business
        # activity happens — the bootstrap provisions users/roles/sessions.)
        for table in ("users", "roles"):
            assert int(_psql_value(db, f"SELECT count(*) FROM {table};")) >= 1, table
        assert _psql_value(db, f"SELECT count(*) FROM companies WHERE id = '{company_id}';") == "1"
        assert _psql_value(db, f"SELECT count(*) FROM branches WHERE id = '{branch_id}';") == "1"

        # The additive branches-UNIQUE exists AND is non-destructive
        # (re-running the guarded DO block succeeds — idempotent guard).
        assert (
            _psql_value(
                db,
                "SELECT count(*) FROM pg_constraint WHERE conname = 'uq_branches_id_tenant';",
            )
            == "1"
        )
        pg_cluster.psql(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint WHERE conname = 'uq_branches_id_tenant'
                ) THEN
                    ALTER TABLE branches ADD CONSTRAINT uq_branches_id_tenant
                        UNIQUE (id, tenant_id);
                END IF;
            END $$;
            """,
            db=dbname,
        )

        # Phase 6 tables are ADDITIVE: present and empty on the upgraded db.
        for table in ("inventory_stock_ledger", "integration_vault"):
            assert int(_psql_value(db, f"SELECT count(*) FROM {table};")) == 0, table

    def test_downgrade_raises_forward_only(self, pg_cluster):
        """§41 chain discipline: attempting the downgrade actually RAISES —
        the chain never destroys schema objects or tenant data."""
        dbname = f"gate_mig_down_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)
        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0010)
        with pytest.raises(Exception) as excinfo:
            command.downgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0009)
        assert "forward-only" in str(excinfo.value).lower()
        # The database stays at the Phase 6 head (nothing was torn down).
        assert _version_rows(db) == [_REVISION_0010]

    def test_delivered_uniqueness_backstop_is_structural(self, pg_cluster):
        """INV-19 DB backstop (R-CF-08): the migration-owned partial UNIQUE
        index ``uq_integration_webhook_deliveries_success (subscription_id,
        event_id) WHERE outcome = 'delivered'`` exists at head, and a SECOND
        committed 'delivered' row for the same (subscription, event) is
        STRUCTURALLY impossible — while failed attempts stay deliberately
        non-unique (every try of the retry ladder is logged)."""
        from pg_test_harness import TenantDatabase

        db = TenantDatabase.create(pg_cluster, f"gate_mig_uq_{uuid.uuid4().hex[:8]}")
        assert _version_rows(db) == [_REVISION_HEAD]
        # The partial UNIQUE index exists at head.
        assert (
            _psql_value(
                db,
                "SELECT count(*) FROM pg_indexes WHERE indexname ="
                " 'uq_integration_webhook_deliveries_success';",
            )
            == "1"
        )

        pair = _DSNPair(db.app_dsn, db.migrator_dsn)
        tenant_id = _provision_into(pair)
        sub_id = str(uuid.uuid4())
        event_id = str(uuid.uuid4())
        # A REAL subscription row (the deliveries table carries a composite
        # FK to it, and the subscription carries a composite FK to the
        # vault): vault-ref only, never a plaintext secret.
        cred_id = str(uuid.uuid4())
        pg_cluster.psql(
            "INSERT INTO integration_vault (id, tenant_id, secret_encrypted)"
            f" VALUES ('{cred_id}', '{tenant_id}', '\\xdeadbeef'::bytea);",
            db=db.dbname,
        )
        pg_cluster.psql(
            "INSERT INTO integration_webhook_subscriptions (id, tenant_id,"
            " endpoint_url, event_filters, signing_credential_ref, max_retries, active)"
            f" VALUES ('{sub_id}', '{tenant_id}', 'https://consumer.test/hook',"
            f" '[\"inventory.stock.low\"]'::jsonb, '{cred_id}', 5, true);",
            db=db.dbname,
        )

        def _delivery_sql(outcome: str) -> str:
            return (
                "INSERT INTO integration_webhook_deliveries (id, tenant_id,"
                " subscription_id, event_id, event_name, attempt, outcome, response_status)"
                f" VALUES (gen_random_uuid(), '{tenant_id}', '{sub_id}', '{event_id}',"
                f" 'inventory.stock.low', 1, '{outcome}', 200);"
            )

        # First delivered row: fine.
        pg_cluster.psql(_delivery_sql("delivered"), db=db.dbname)
        # A SECOND delivered row for the same (subscription, event) must be
        # refused BY THE DATABASE (the structural backstop, independent of
        # every application guard). The insert attempts to succeed and
        # announces it if the backstop is gone; unique_violation is the
        # expected (swallowed) outcome.
        pg_cluster.psql(
            "DO $$ BEGIN"
            " BEGIN"
            f" {_delivery_sql('delivered')}"
            "   RAISE EXCEPTION 'SECOND_DELIVERED_INSERT_SUCCEEDED';"
            " EXCEPTION WHEN unique_violation THEN NULL; END;"
            "END $$;",
            db=db.dbname,
        )
        assert (
            _psql_value(
                db,
                f"SELECT count(*) FROM integration_webhook_deliveries"
                f" WHERE subscription_id = '{sub_id}' AND event_id = '{event_id}'"
                f" AND outcome = 'delivered';",
            )
            == "1"
        )
        # Failed attempts are deliberately NOT unique: the retry ladder
        # logs every try.
        pg_cluster.psql(_delivery_sql("failed"), db=db.dbname)
        pg_cluster.psql(_delivery_sql("failed"), db=db.dbname)
        assert (
            _psql_value(
                db,
                f"SELECT count(*) FROM integration_webhook_deliveries"
                f" WHERE subscription_id = '{sub_id}' AND event_id = '{event_id}'"
                f" AND outcome = 'failed';",
            )
            == "2"
        )


class TestGateHistoricalMigrationIntegrity:
    def test_committed_chain_files_are_byte_identical(self):
        """0001-0009 on disk match the committed blobs exactly (ADR-0001:
        historical documents are not rewritten). Any drift = CRITICAL."""
        names = (
            "20260919_0001_phase1_platform_foundation.py",
            "20260919_0002_phase1_rls_roles_pgcrypto.py",
            "20260919_0003_phase1_jobs_system_policy.py",
            "20260920_0004_session_tenant_active.py",
            "20260921_0005_csrf_and_jobs_scope.py",
            "20260923_0006_phase2_business_foundation.py",
            "20260924_0007_phase3_crm.py",
            "20260925_0008_phase4_sales.py",
            "20260926_0009_phase5_purchase.py",
        )
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
            cwd=str(_REPO_ROOT),
        ).stdout.strip()
        for name in names:
            path = _MIGRATIONS_DIR / "versions" / name
            assert path.exists(), name
            rel = path.relative_to(top).as_posix()
            out = subprocess.run(
                ["git", "-C", top, "show", f"HEAD:{rel}"],
                capture_output=True,
                text=False,
                check=False,
            )
            if out.returncode != 0:
                pytest.fail(f"git show failed for {name}: {out.stderr!r}")
            committed = out.stdout
            on_disk = path.read_bytes()
            assert hashlib.sha256(committed).hexdigest() == hashlib.sha256(on_disk).hexdigest(), (
                f"{name} drifted from the committed blob"
            )
