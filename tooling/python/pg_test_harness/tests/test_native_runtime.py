"""Native PostgreSQL bootstrap and real HTTP server, without Docker."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from pg_test_harness import PG_BIN, PostgresCluster
from pg_test_harness.tests.conftest import provision_account

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL binaries required")


def test_development_bootstrap_uses_separate_restricted_roles():
    import psycopg

    from corebase_core.migrations.runner import run_migrations

    cluster = PostgresCluster()
    cluster.start()
    try:
        cluster.psql("CREATE DATABASE corebase")
        root = Path(__file__).resolve().parents[4]
        sql = (root / "docker/postgres/init/01-roles.sql").read_text(encoding="utf-8")
        cluster.psql(sql, db="corebase")
        # Re-running initialization must not fail or widen runtime privileges.
        cluster.psql(sql, db="corebase")
        dsn = f"postgresql://corebase_app:corebase_dev@127.0.0.1:{cluster.port}/corebase"
        with psycopg.connect(dsn) as connection:
            posture = connection.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls"
                " FROM pg_roles WHERE rolname = current_user"
            ).fetchone()
            assert posture == (False, False, False, False)
            assert connection.execute(
                "SELECT has_schema_privilege(current_user, 'public', 'CREATE')"
            ).fetchone() == (False,)
        migrator = dsn.replace("corebase_app:", "corebase_migrator:")
        run_migrations(migrator)
        with psycopg.connect(migrator) as connection:
            assert connection.execute("SELECT version_num FROM alembic_version").fetchone()
    finally:
        cluster.stop()


def test_native_server_can_authenticate_against_postgres():
    import httpx

    tenant = provision_account("native")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, "-m", "corebase_application.runtime", "--port", str(port)],
        env={**os.environ, "COREBASE_MODULES": "[]"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5) as client:
            deadline = time.monotonic() + 20
            while True:
                assert process.poll() is None, "native server exited during startup"
                try:
                    response = client.get("/api/v1/health")
                    if response.status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                assert time.monotonic() < deadline, "native server did not start"
                time.sleep(0.1)
            response = client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_slug": tenant.slug,
                    "email": tenant.admin_email,
                    "password": tenant.admin_password,
                },
            )
            assert response.status_code == 200, response.text
            assert client.get("/api/v1/auth/me").status_code == 200
            assert client.get("/api/v1/sales/orders").status_code == 404
    finally:
        process.terminate()
        process.wait(timeout=15)
