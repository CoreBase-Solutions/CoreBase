"""Restore a complete real database and local storage into fresh destinations."""

import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from corebase_application.backup import create_backup, restore_backup, verify_backup
from corebase_core.settings import Settings
from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="native PostgreSQL is required")


def test_real_backup_restore_preserves_data_rls_and_files(api_env, pg_cluster, tmp_path):
    from pg_test_harness.tests.conftest import provision_account

    tenant = provision_account(f"restore-{uuid4().hex[:8]}")
    storage = tmp_path / "source-files"
    storage.mkdir()
    (storage / "example.bin").write_bytes(b"durable storage proof")
    settings = Settings(
        database_url=os.environ["COREBASE_DATABASE_URL"],
        database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
        storage_local_root=str(storage),
        env="test",
    )
    archive = create_backup(settings, tmp_path / "backup")
    verify_backup(archive)
    dbname = "restore_" + uuid4().hex
    pg_cluster.psql(f"CREATE DATABASE {dbname} OWNER corebase_migrator", db="postgres")
    target = make_conninfo(settings.database_migrator_url.get_secret_value(), dbname=dbname)
    files = tmp_path / "restored-files"
    restore_backup(archive, target, files)
    assert (files / "example.bin").read_bytes() == b"durable storage proof"
    with psycopg.connect(target) as connection:
        assert connection.execute(
            "SELECT slug FROM tenants WHERE id = %s", (tenant.tenant_id,)
        ).fetchone() == (tenant.slug,)
        assert connection.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'users'"
        ).fetchone() == (True, True)
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0041_fleet_service_cost",
        )
    runtime = make_conninfo(settings.database_url.get_secret_value(), dbname=dbname)
    with psycopg.connect(runtime) as connection:
        assert connection.execute("SELECT count(*) FROM users").fetchone() == (0,)
        connection.execute(
            "SELECT set_config('corebase.tenant_id', %s, true)", (str(tenant.tenant_id),)
        )
        assert connection.execute(
            "SELECT email FROM users WHERE email = %s", (tenant.admin_email,)
        ).fetchone() == (tenant.admin_email,)
    with pytest.raises(ValueError, match="must not exist"):
        restore_backup(archive, target, files)
    with pytest.raises(ValueError, match="must be empty"):
        restore_backup(archive, target, tmp_path / "another-files")
    (archive / "storage/example.bin").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="integrity"):
        verify_backup(archive)
