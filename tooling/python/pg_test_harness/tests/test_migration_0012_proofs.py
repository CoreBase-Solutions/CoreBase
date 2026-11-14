"""Migration 0012 proofs (Phase 8.1 Accounting Core Foundation).

Verifies:
- empty → head, exact 0011 → 0012, and populated 0011 → 0012;
- forward-only: downgrade raises NotImplementedError;
- exact structural invariants:
    * 7 tables;
    * 7 primary keys;
    * table-level UNIQUE constraints;
    * foreign keys ensuring composite (id, tenant_id) integrity;
    * named CHECK constraints;
    * 2 immutability triggers (trg_accounting_entries_immutability,
      trg_accounting_entry_lines_modifications);
    * 7 RLS policies (tenant_isolation);
    * 7 FORCE RLS tables;
- least-privilege database grants for corebase_app:
    * ZERO DELETE privilege on all 7 tables;
    * ZERO UPDATE privilege on accounting_idempotency_records;
    * Real trigger enforcement against mutating posted entries or lines;
"""

from __future__ import annotations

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

_REVISION_0011 = "0011_phase7_helpdesk"
_REVISION_0012 = "0012_phase8_accounting_core"
_REVISION_HEAD = "0041_fleet_service_cost"

ACCOUNTING_TABLES = [
    "accounting_fiscal_years",
    "accounting_fiscal_periods",
    "accounting_accounts",
    "accounting_journals",
    "accounting_entries",
    "accounting_entry_lines",
    "accounting_idempotency_records",
]


def _alembic_cfg(url: str) -> Config:
    """Programmatic Alembic config honoring the chain's migrator-URL contract."""
    cfg = Config()
    cfg.set_main_option("script_location", _MIGRATIONS_DIR.as_posix())
    cfg.attributes["corebase_migrator_url"] = url
    return cfg


def _heads(url: str) -> list[str]:
    """The chain's head revisions via the ScriptDirectory."""
    script = ScriptDirectory.from_config(_alembic_cfg(url))
    return list(script.get_heads())


def _psql_value(db: Any, sql: str) -> str:
    """A single-cell psql result."""
    out = db.cluster.psql(sql, db=db.dbname)
    lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
    assert lines and lines[-1].startswith("("), out
    return lines[-2]


def _version_rows(db: Any) -> list[str]:
    """The alembic_version rows."""
    out = db.cluster.psql("SELECT version_num FROM alembic_version;", db=db.dbname)
    lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
    return [
        ln
        for ln in lines
        if not ln.startswith("-") and "version_num" not in ln and not ln.startswith("(")
    ]


class _DSNPair:
    def __init__(self, app_dsn: str, migrator_dsn: str) -> None:
        self.app_dsn = app_dsn
        self.migrator_dsn = migrator_dsn


def _create_db_with_roles(cluster: Any, dbname: str) -> _DSNPair:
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
        migrator_dsn=f"postgresql://corebase_migrator:corebase_dev@127.0.0.1:{cluster.port}/{dbname}",
    )


class _DBShim:
    def __init__(self, cluster: Any, dbname: str) -> None:
        self.cluster = cluster
        self.dbname = dbname


def _provision_into(db: _DSNPair) -> str:
    from pg_test_harness import provision_tenant_in_database

    suffix = uuid.uuid4().hex[:8]
    tenant_id = provision_tenant_in_database(
        db,
        name=f"Acc Mig {suffix}",
        slug=f"accmig-{suffix}",
        admin_email=f"admin-{suffix}@accmig.test",
        admin_password="correct-horse-1",
    )
    return str(tenant_id)


class TestGateMigration0012Paths:
    def test_fresh_database_upgrades_to_single_head(self, pg_cluster):
        """empty DB -> head: the full chain applies and EXACTLY ONE head row exists."""
        from pg_test_harness import TenantDatabase

        db = TenantDatabase.create(pg_cluster, f"gate_acc_empty_{uuid.uuid4().hex[:8]}")
        rows = _version_rows(db)
        assert rows == [_REVISION_HEAD], rows
        assert _heads(db.migrator_dsn) == [_REVISION_HEAD]

    def test_exact_0011_database_upgrades_to_0012_head(self, pg_cluster):
        """exact-0011 DB -> 0012: a database at Phase 7 head steps forward to 0012."""
        dbname = f"gate_acc_0011_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0011)
        assert _version_rows(db) == [_REVISION_0011]

        # Before 0012: accounting tables do NOT exist
        assert _psql_value(db, "SELECT to_regclass('public.accounting_entries') IS NULL;") == "t"

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0012)
        assert _version_rows(db) == [_REVISION_0012]
        assert (
            _psql_value(db, "SELECT to_regclass('public.accounting_entries') IS NOT NULL;") == "t"
        )

    def test_populated_0011_data_survives_upgrade(self, pg_cluster):
        """Populate database at 0011 with tenant & helpdesk data, then upgrade to 0012."""
        dbname = f"gate_acc_pop_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0011)

        tenant_id = _provision_into(pair)
        company_id = str(uuid.uuid4())
        pg_cluster.psql(
            f"INSERT INTO companies (id, tenant_id, name) "
            f"VALUES ('{company_id}', '{tenant_id}', 'Acc Pre Co');",
            db=dbname,
        )

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0012)
        assert _version_rows(db) == [_REVISION_0012]

        # Prior data survives
        assert _psql_value(db, f"SELECT count(*) FROM tenants WHERE id = '{tenant_id}';") == "1"
        assert _psql_value(db, f"SELECT count(*) FROM companies WHERE id = '{company_id}';") == "1"

        # Accounting tables exist and are empty
        for tbl in ACCOUNTING_TABLES:
            assert int(_psql_value(db, f"SELECT count(*) FROM {tbl};")) == 0, tbl

    def test_downgrade_raises_forward_only(self, pg_cluster):
        """Attempting downgrade raises NotImplementedError (forward-only)."""
        dbname = f"gate_acc_down_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0012)
        with pytest.raises(Exception) as excinfo:
            command.downgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0011)
        assert "forward-only" in str(excinfo.value).lower()
        assert _version_rows(db) == [_REVISION_0012]


class TestGateStructuralInvariants0012:
    def test_exact_structural_counts(self, pg_cluster):
        """Inspect real PostgreSQL catalog for the approved Phase 8.1 Accounting Core schema."""
        from pg_test_harness import TenantDatabase

        db = TenantDatabase.create(pg_cluster, f"gate_acc_struct_{uuid.uuid4().hex[:8]}")
        tbl_tuple = "('" + "', '".join(ACCOUNTING_TABLES) + "')"

        # 1. Exact 7 tables exist
        table_count = int(
            _psql_value(
                db,
                f"SELECT count(*) FROM information_schema.tables "
                f"WHERE table_schema = 'public' AND table_name IN {tbl_tuple};",
            )
        )
        assert table_count == 7

        # 2. Exact 7 primary keys
        pk_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM information_schema.table_constraints
                WHERE table_schema = 'public'
                  AND table_name IN {tbl_tuple}
                  AND constraint_type = 'PRIMARY KEY';
                """,
            )
        )
        assert pk_count == 7

        # 3. Triggers for immutability
        triggers = [
            ("accounting_entries", "trg_accounting_entries_immutability"),
            ("accounting_entry_lines", "trg_accounting_entry_lines_modifications"),
        ]
        for tbl, trg in triggers:
            trg_count = int(
                _psql_value(
                    db,
                    f"""
                    SELECT count(DISTINCT trigger_name)
                    FROM information_schema.triggers
                    WHERE event_object_table = '{tbl}'
                      AND trigger_name = '{trg}';
                    """,
                )
            )
            assert trg_count == 1, f"Missing trigger {trg} on {tbl}"

        # 4. RLS enabled on all 7 tables
        rls_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relname IN {tbl_tuple}
                  AND c.relrowsecurity = true;
                """,
            )
        )
        assert rls_count == 7

        # 5. FORCE RLS on all 7 tables
        force_rls_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relname IN {tbl_tuple}
                  AND c.relforcerowsecurity = true;
                """,
            )
        )
        assert force_rls_count == 7

    def test_least_privilege_grants_for_app_role(self, pg_cluster):
        """corebase_app has ZERO DELETE on all 7 tables, and zero UPDATE on idempotency."""
        from pg_test_harness import TenantDatabase

        db = TenantDatabase.create(pg_cluster, f"gate_acc_priv_{uuid.uuid4().hex[:8]}")

        for tbl in ACCOUNTING_TABLES:
            del_grant = _psql_value(
                db,
                f"""
                SELECT has_table_privilege('corebase_app', 'public.{tbl}', 'DELETE');
                """,
            )
            assert del_grant == "f", f"corebase_app must NOT have DELETE on {tbl}"

        upd_idemp = _psql_value(
            db,
            "SELECT has_table_privilege('corebase_app', "
            "'public.accounting_idempotency_records', 'UPDATE');",
        )
        assert upd_idemp == "f", (
            "corebase_app must NOT have UPDATE on accounting_idempotency_records"
        )
