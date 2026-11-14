"""Migration 0011 proofs (Phase 7 Helpdesk / Service Management v1).

Verifies:
- empty → head, exact 0010 → 0011, and populated 0010 → 0011;
- forward-only: downgrade raises;
- exact structural invariant counts:
    * 8 tables;
    * 8 primary keys;
    * 17 table-level UNIQUE constraints;
    * 2 partial unique indexes;
    * 8 non-unique indexes;
    * 26 foreign keys;
    * 19 named CHECK constraints;
    * 1 business trigger (trg_resolution_cycles_immutable);
    * 8 RLS policies (tenant_isolation);
    * 8 FORCE RLS tables;
- least-privilege database grants for corebase_app:
    * ZERO DELETE privilege on all 8 tables;
    * ZERO UPDATE privilege on SLA policies, SLA rules, messages, idempotency;
    * Allowed SELECT/INSERT/UPDATE on mutable entities;
    * Allowed SELECT/INSERT on append-only entities;
- historical migration integrity: 0001-0010 match committed git blobs byte-for-byte.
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

_REVISION_0010 = "0010_phase6_inventory"
_REVISION_0011 = "0011_phase7_helpdesk"
_REVISION_HEAD = "0041_fleet_service_cost"

HELPDESK_TABLES = [
    "helpdesk_teams",
    "helpdesk_team_members",
    "helpdesk_sla_policies",
    "helpdesk_sla_rules",
    "helpdesk_tickets",
    "helpdesk_ticket_resolution_cycles",
    "helpdesk_ticket_messages",
    "helpdesk_ticket_idempotency",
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
        name=f"Helpdesk Mig {suffix}",
        slug=f"hdmig-{suffix}",
        admin_email=f"admin-{suffix}@hdmig.test",
        admin_password="correct-horse-1",
    )
    return str(tenant_id)


class TestGateMigration0011Paths:
    def test_fresh_database_upgrades_to_single_head(self, pg_cluster):
        """empty DB -> head: the full chain applies and EXACTLY ONE head row exists."""
        from pg_test_harness import TenantDatabase

        db = TenantDatabase.create(pg_cluster, f"gate_hd_empty_{uuid.uuid4().hex[:8]}")
        rows = _version_rows(db)
        assert rows == [_REVISION_HEAD], rows
        assert _heads(db.migrator_dsn) == [_REVISION_HEAD]

    def test_exact_0010_database_upgrades_to_0011_head(self, pg_cluster):
        """exact-0010 DB -> 0011: a database at Phase 6 head steps forward to 0011."""
        dbname = f"gate_hd_0010_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0010)
        assert _version_rows(db) == [_REVISION_0010]

        # Before 0011: helpdesk tables do NOT exist
        assert _psql_value(db, "SELECT to_regclass('public.helpdesk_tickets') IS NULL;") == "t"

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0011)
        assert _version_rows(db) == [_REVISION_0011]
        assert _psql_value(db, "SELECT to_regclass('public.helpdesk_tickets') IS NOT NULL;") == "t"

    def test_populated_0010_data_survives_upgrade(self, pg_cluster):
        """Populate database at 0010 with tenant & inventory data, then upgrade to 0011."""
        dbname = f"gate_hd_pop_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0010)

        tenant_id = _provision_into(pair)
        company_id = str(uuid.uuid4())
        branch_id = str(uuid.uuid4())
        warehouse_id = str(uuid.uuid4())
        pg_cluster.psql(
            f"INSERT INTO companies (id, tenant_id, name) "
            f"VALUES ('{company_id}', '{tenant_id}', 'HD Pre Co');",
            db=dbname,
        )
        pg_cluster.psql(
            f"INSERT INTO branches (id, tenant_id, company_id, name) "
            f"VALUES ('{branch_id}', '{tenant_id}', '{company_id}', 'HQ Branch');",
            db=dbname,
        )
        pg_cluster.psql(
            "INSERT INTO inventory_warehouses (id, tenant_id, branch_id, company_id, code, name) "
            f"VALUES ('{warehouse_id}', '{tenant_id}', '{branch_id}', "
            f"'{company_id}', 'WH-1', 'Central WH');",
            db=dbname,
        )

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0011)
        assert _version_rows(db) == [_REVISION_0011]

        # Prior data survives
        assert _psql_value(db, f"SELECT count(*) FROM tenants WHERE id = '{tenant_id}';") == "1"
        assert _psql_value(db, f"SELECT count(*) FROM companies WHERE id = '{company_id}';") == "1"
        assert _psql_value(db, f"SELECT count(*) FROM branches WHERE id = '{branch_id}';") == "1"
        assert (
            _psql_value(
                db, f"SELECT count(*) FROM inventory_warehouses WHERE id = '{warehouse_id}';"
            )
            == "1"
        )

        # Helpdesk tables exist and are empty
        for tbl in HELPDESK_TABLES:
            assert int(_psql_value(db, f"SELECT count(*) FROM {tbl};")) == 0, tbl

    def test_downgrade_raises_forward_only(self, pg_cluster):
        """Attempting downgrade raises NotImplementedError (forward-only)."""
        dbname = f"gate_hd_down_{uuid.uuid4().hex[:8]}"
        pair = _create_db_with_roles(pg_cluster, dbname)
        db = _DBShim(pg_cluster, dbname)

        command.upgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0011)
        with pytest.raises(Exception) as excinfo:
            command.downgrade(_alembic_cfg(pair.migrator_dsn), _REVISION_0010)
        assert "forward-only" in str(excinfo.value).lower()
        assert _version_rows(db) == [_REVISION_0011]


class TestGateStructuralInvariants:
    def test_exact_structural_counts(self, pg_cluster):
        """Inspect real PostgreSQL catalog for the approved Phase 7 Helpdesk schema truth."""
        from pg_test_harness import TenantDatabase

        db = TenantDatabase.create(pg_cluster, f"gate_hd_struct_{uuid.uuid4().hex[:8]}")
        tbl_tuple = "('" + "', '".join(HELPDESK_TABLES) + "')"

        # 1. Exact 8 tables exist
        table_count = int(
            _psql_value(
                db,
                f"SELECT count(*) FROM information_schema.tables "
                f"WHERE table_schema = 'public' AND table_name IN {tbl_tuple};",
            )
        )
        assert table_count == 8

        # 2. Exact 8 primary keys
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
        assert pk_count == 8

        # 3. Exact 17 table-level UNIQUE constraints
        unique_constraints_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM information_schema.table_constraints
                WHERE table_schema = 'public'
                  AND table_name IN {tbl_tuple}
                  AND constraint_type = 'UNIQUE';
                """,
            )
        )
        assert unique_constraints_count == 17

        # 4. Exact 2 partial unique indexes
        partial_unique_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM pg_index i
                JOIN pg_class c ON c.oid = i.indexrelid
                JOIN pg_class t ON t.oid = i.indrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = 'public'
                  AND t.relname IN {tbl_tuple}
                  AND i.indisunique = true
                  AND i.indpred IS NOT NULL;
                """,
            )
        )
        assert partial_unique_count == 2

        # 5. Exact 8 non-unique indexes
        non_unique_index_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM pg_index i
                JOIN pg_class c ON c.oid = i.indexrelid
                JOIN pg_class t ON t.oid = i.indrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = 'public'
                  AND t.relname IN {tbl_tuple}
                  AND i.indisunique = false;
                """,
            )
        )
        assert non_unique_index_count == 8

        # 6. Exact 26 foreign keys
        fk_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM information_schema.table_constraints
                WHERE table_schema = 'public'
                  AND table_name IN {tbl_tuple}
                  AND constraint_type = 'FOREIGN KEY';
                """,
            )
        )
        assert fk_count == 26

        # 7. Exact 19 named CHECK constraints (excluding NOT NULL checks)
        check_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM information_schema.table_constraints
                WHERE table_schema = 'public'
                  AND table_name IN {tbl_tuple}
                  AND constraint_type = 'CHECK'
                  AND constraint_name NOT LIKE '%_not_null';
                """,
            )
        )
        assert check_count == 19

        # 8. Business trigger on resolution cycles
        trigger_count = int(
            _psql_value(
                db,
                """
                SELECT count(*)
                FROM information_schema.triggers
                WHERE event_object_table = 'helpdesk_ticket_resolution_cycles'
                  AND trigger_name = 'trg_resolution_cycles_immutable';
                """,
            )
        )
        assert trigger_count == 1

        # 9. RLS enabled on all 8 tables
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
        assert rls_count == 8

        # 10. FORCE RLS on all 8 tables
        forcerls_count = int(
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
        assert forcerls_count == 8

        # 11. Exactly 8 RLS policies named tenant_isolation
        policy_count = int(
            _psql_value(
                db,
                f"""
                SELECT count(*)
                FROM pg_policy p
                JOIN pg_class c ON c.oid = p.polrelid
                WHERE c.relname IN {tbl_tuple}
                  AND p.polname = 'tenant_isolation';
                """,
            )
        )
        assert policy_count == 8


class TestGateLeastPrivilegeGrants:
    def test_runtime_privilege_matrix_for_corebase_app(self, pg_cluster):
        """corebase_app has ZERO DELETE across all 8 Helpdesk tables,
        ZERO UPDATE on append-only/immutable tables, and allowed SELECT/INSERT/UPDATE."""
        from pg_test_harness import TenantDatabase

        db = TenantDatabase.create(pg_cluster, f"gate_hd_grants_{uuid.uuid4().hex[:8]}")

        # Check privilege in information_schema.table_privileges
        def has_privilege(table: str, priv: str) -> bool:
            val = _psql_value(
                db,
                f"""
                SELECT has_table_privilege('corebase_app', '{table}', '{priv}');
                """,
            )
            return val == "t"

        # 1. DELETE is DENIED on all 8 tables
        for tbl in HELPDESK_TABLES:
            assert not has_privilege(tbl, "DELETE"), f"corebase_app must not have DELETE on {tbl}"

        # 2. Append-only tables: NO UPDATE
        append_only_tables = [
            "helpdesk_sla_policies",
            "helpdesk_sla_rules",
            "helpdesk_ticket_messages",
            "helpdesk_ticket_idempotency",
        ]
        for tbl in append_only_tables:
            assert not has_privilege(tbl, "UPDATE"), f"corebase_app must not have UPDATE on {tbl}"
            assert has_privilege(tbl, "SELECT"), f"corebase_app must have SELECT on {tbl}"
            assert has_privilege(tbl, "INSERT"), f"corebase_app must have INSERT on {tbl}"

        # 3. Mutable tables: SELECT, INSERT, UPDATE allowed
        mutable_tables = [
            "helpdesk_teams",
            "helpdesk_team_members",
            "helpdesk_tickets",
            "helpdesk_ticket_resolution_cycles",
        ]
        for tbl in mutable_tables:
            assert has_privilege(tbl, "SELECT"), f"corebase_app must have SELECT on {tbl}"
            assert has_privilege(tbl, "INSERT"), f"corebase_app must have INSERT on {tbl}"
            assert has_privilege(tbl, "UPDATE"), f"corebase_app must have UPDATE on {tbl}"


class TestGateHistoricalMigrationIntegrity:
    def test_committed_chain_files_are_byte_identical(self):
        """0001-0010 on disk match the committed blobs exactly (ADR-0001)."""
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
            "20260929_0010_phase6_inventory_integration.py",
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
