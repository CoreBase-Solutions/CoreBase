"""A development restart must preserve records and normal database security/durability."""

import json
import os
import socket
import subprocess
import sys

import psycopg
import pytest

from corebase_application.dev import LocalConfig, load_config
from corebase_core import grant_native_owner_access


def test_local_credentials_are_stable_and_not_in_model_repr(tmp_path):
    config = load_config(tmp_path)
    again = load_config(tmp_path)
    assert config == again
    for secret in (config.password, config.postgres_password, config.app_password):
        assert secret not in repr(config)
    assert config.password != config.app_password != config.migrator_password


def test_native_development_restart_preserves_records_and_security(tmp_path):
    pytest.importorskip("postgresql_binaries")
    grant_native_owner_access(tmp_path.parent)
    grant_native_owner_access(tmp_path)
    state = tmp_path / "persistent-local"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    def command(action):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "corebase_application.dev",
                action,
                "--state-dir",
                str(state),
                "--database-port",
                str(port),
            ],
            env={**os.environ, "COREBASE_ENV": "development"},
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
        )

    def snapshot(config):
        with psycopg.connect(
            host="127.0.0.1",
            port=config.port,
            dbname=config.database,
            user="postgres",
            password=config.postgres_password,
        ) as connection:
            for option in ("fsync", "synchronous_commit", "full_page_writes"):
                assert connection.execute("SHOW " + option).fetchone() == ("on",)
            assert connection.execute("SHOW listen_addresses").fetchone() == ("127.0.0.1",)
            assert connection.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles"
                " WHERE rolname = 'corebase_app'"
            ).fetchone() == (False, False, False, False)
            return {
                table: connection.execute(f"SELECT id FROM {table} ORDER BY id").fetchall()
                for table in ("tenants", "users", "parties", "crm_contacts", "helpdesk_tickets")
            }

    try:
        initialized = command("init")
        assert initialized.returncode == 0, initialized.stdout + initialized.stderr
        config = LocalConfig.model_validate_json((state / "database.json").read_text())
        assert config.setup_complete
        before = snapshot(config)
        assert len(before["crm_contacts"]) == len(before["helpdesk_tickets"]) == 1
        with pytest.raises(psycopg.OperationalError):
            psycopg.connect(
                host="127.0.0.1",
                port=port,
                user="postgres",
                dbname="postgres",
                password="incorrect-password",
                connect_timeout=3,
            )
        stopped = command("stop-db")
        assert stopped.returncode == 0, stopped.stderr
        restarted = command("init")
        assert restarted.returncode == 0, restarted.stdout + restarted.stderr
        assert snapshot(config) == before
        login = json.loads((state / "login.json").read_text())
        assert login["password"] == config.password
    finally:
        if (state / "database.json").exists():
            command("stop-db")
