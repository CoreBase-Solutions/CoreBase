"""Persistent, loopback-only local development environment. Never a production bootstrap.

Uses the optional PostgreSQL binaries from requirements.lock. Database files and
random credentials stay under the ignored .data directory, with normal PostgreSQL
durability and SCRAM authentication. No existing database service is modified.
"""

import argparse
import asyncio
import base64
import json
import os
import secrets
import socket
import subprocess
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import psycopg
from psycopg import sql
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text

from corebase_core import grant_native_owner_access, provision_tenant
from corebase_core.db import dispose_engines, maintenance_session
from corebase_core.migrations.runner import run_migrations
from corebase_core.settings import get_settings

from . import create_application
from .runtime import loop_factory, serve


class LocalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    owner: Literal["corebase-local-development"] = "corebase-local-development"
    port: int = Field(default=55432, ge=1024, le=65535)
    database: Literal["corebase_local"] = "corebase_local"
    postgres_password: str = Field(repr=False)
    app_password: str = Field(repr=False)
    migrator_password: str = Field(repr=False)
    vault_key: str = Field(repr=False)
    workspace: Literal["corebase-local"] = "corebase-local"
    email: Literal["admin@corebase.local"] = "admin@corebase.local"
    password: str = Field(repr=False)
    setup_complete: bool = False


def save_config(state: Path, config: LocalConfig) -> None:
    state.mkdir(parents=True, exist_ok=True)
    grant_native_owner_access(state)
    path = state / "database.json"
    path.write_text(config.model_dump_json(indent=2), encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)


def load_config(state: Path, port: int = 55432) -> LocalConfig:
    path = state / "database.json"
    if path.exists():
        return LocalConfig.model_validate_json(path.read_text(encoding="utf-8"))
    config = LocalConfig(
        port=port,
        postgres_password=secrets.token_urlsafe(24),
        app_password=secrets.token_urlsafe(24),
        migrator_password=secrets.token_urlsafe(24),
        vault_key=base64.b64encode(secrets.token_bytes(32)).decode(),
        password="Local-" + secrets.token_urlsafe(12),
    )
    save_config(state, config)
    return config


def pg_command(
    *args: str, check: bool = True, capture: bool = True
) -> subprocess.CompletedProcess[str]:
    try:
        import postgresql_binaries
    except ImportError as exc:
        raise RuntimeError(
            "Install requirements.lock to use the optional native dev database"
        ) from exc
    binary = Path(postgresql_binaries.bin()) / ("pg_ctl.exe" if os.name == "nt" else "pg_ctl")
    result = subprocess.run(
        [str(binary), *args],
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.PIPE if capture else subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        text=True,
        timeout=60,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
    if check and result.returncode:
        raise RuntimeError(
            f"PostgreSQL control failed: {(result.stderr or 'see postgres.log').strip()}"
        )
    return result


def ensure_postgres(state: Path, config: LocalConfig) -> None:
    import tempfile

    import postgresql_binaries

    data = state / "postgres"
    if not (data / "PG_VERSION").exists():
        with tempfile.NamedTemporaryFile("w", dir=state, delete=False, encoding="utf-8") as pw:
            pw.write(config.postgres_password)
            password_file = Path(pw.name)
        try:
            grant_native_owner_access(password_file)
            binary = Path(postgresql_binaries.bin()) / (
                "initdb.exe" if os.name == "nt" else "initdb"
            )
            result = subprocess.run(
                [
                    str(binary),
                    "-D",
                    str(data),
                    "-U",
                    "postgres",
                    "--auth-host=scram-sha-256",
                    "--auth-local=scram-sha-256",
                    "--pwfile",
                    str(password_file),
                    "-E",
                    "UTF8",
                    "--no-instructions",
                ],
                capture_output=True,
                text=True,
                timeout=60,
                creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
            )
            if result.returncode:
                raise RuntimeError(f"Local database initialization failed: {result.stderr.strip()}")
        finally:
            password_file.unlink(missing_ok=True)
        grant_native_owner_access(data, recursive=True)
    status = pg_command("status", "-D", str(data), check=False)
    if status.returncode:
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", config.port)) == 0:
                raise RuntimeError(f"Port {config.port} is in use; no existing server was changed")
        pg_command(
            "start",
            "-D",
            str(data),
            "-l",
            str(state / "postgres.log"),
            "-w",
            "-t",
            "30",
            "-o",
            f"-h 127.0.0.1 -p {config.port}",
            capture=False,
        )
    # Prove the target is our own cluster before performing any role/DDL work.
    with admin_connection(config) as connection:
        found = connection.execute("SHOW data_directory").fetchone()
        if found is None or Path(found[0]).resolve() != data.resolve():
            raise RuntimeError(
                "Database directory mismatch; refusing to change an unrelated server"
            )


def admin_connection(config: LocalConfig, database: str = "postgres") -> psycopg.Connection[Any]:
    return psycopg.connect(
        host="127.0.0.1",
        port=config.port,
        dbname=database,
        user="postgres",
        password=config.postgres_password,
        autocommit=True,
        connect_timeout=5,
    )


def ensure_database(config: LocalConfig) -> None:
    with admin_connection(config) as connection:
        for name, password, bypass in (
            ("corebase_app", config.app_password, "NOBYPASSRLS"),
            ("corebase_migrator", config.migrator_password, "BYPASSRLS"),
        ):
            exists = connection.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)
            ).fetchone()
            if not exists:
                connection.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(name),
                        sql.Literal(password),
                    )
                )
            connection.execute(
                sql.SQL("ALTER ROLE {} NOSUPERUSER NOCREATEDB NOCREATEROLE {}").format(
                    sql.Identifier(name), sql.SQL(bypass)
                )
            )
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (config.database,)
        ).fetchone()
        if not exists:
            connection.execute(
                sql.SQL("CREATE DATABASE {} OWNER corebase_migrator").format(
                    sql.Identifier(config.database)
                )
            )
    with admin_connection(config, config.database) as connection:
        connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        connection.execute("GRANT USAGE ON SCHEMA public TO corebase_app")
        connection.execute("GRANT USAGE, CREATE ON SCHEMA public TO corebase_migrator")


def environment(state: Path, config: LocalConfig) -> dict[str, str]:
    address = f"127.0.0.1:{config.port}/{config.database}"
    return {
        "COREBASE_ENV": "development",
        "COREBASE_DATABASE_URL": f"postgresql://corebase_app:{config.app_password}@{address}",
        "COREBASE_DATABASE_MIGRATOR_URL": f"postgresql://corebase_migrator:{config.migrator_password}@{address}",
        "COREBASE_VAULT_KEY": config.vault_key,
        "COREBASE_STORAGE_LOCAL_ROOT": str(state / "storage"),
        "COREBASE_MODULES": '["crm","helpdesk","projects"]',
    }


async def seed_workspace(config: LocalConfig) -> None:
    import httpx

    from corebase_crm import CRM_MANIFEST
    from corebase_helpdesk import HELPDESK_MANIFEST
    from corebase_projects import PROJECTS_MANIFEST

    settings = get_settings()
    async with maintenance_session(settings) as session:
        existing = (
            await session.execute(
                text("SELECT id FROM tenants WHERE slug = :slug"), {"slug": config.workspace}
            )
        ).first()
        if existing is None:
            await provision_tenant(
                session,
                name="CoreBase Local",
                slug=config.workspace,
                admin_email=config.email,
                admin_name="Local Admin",
                admin_password=SecretStr(config.password),
            )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_application(["crm", "helpdesk", "projects"])),
        base_url="http://local-development",
    ) as client:

        async def call(path: str, body: dict[str, Any] | None = None) -> Any:
            if body is None:
                response = await client.get("/api/v1" + path)
            else:
                headers = (
                    {"Idempotency-Key": "corebase-local-setup-ticket-v1"}
                    if path == "/helpdesk/tickets"
                    else {}
                )
                response = await client.post("/api/v1" + path, json=body, headers=headers)
            if response.status_code not in (200, 201, 204):
                raise RuntimeError(
                    f"Local setup {path} failed ({response.status_code}): {response.text}"
                )
            return response.json() if response.status_code != 204 else None

        await call(
            "/auth/login",
            {"tenant_slug": config.workspace, "email": config.email, "password": config.password},
        )
        records = {row["name"]: row for row in await call("/modules")}
        for manifest in (CRM_MANIFEST, HELPDESK_MANIFEST, PROJECTS_MANIFEST):
            name = str(manifest["name"])
            record = records.get(name)
            if record is None:
                record = await call("/modules/register", {"manifest": manifest})
            if record["state"] == "disabled":
                raise RuntimeError(
                    f"{name} was deliberately disabled; local setup will not re-enable it"
                )
            if record["state"] == "registered":
                record = await call("/modules/available", {"module": name})
            if record["state"] == "available":
                record = await call("/modules/install", {"module": name})
            if record["state"] == "installed":
                await call(
                    "/modules/consent/grant",
                    {"module": name, "permissions": [p["key"] for p in manifest["permissions"]]},
                )
                await call("/modules/enable", {"module": name})
        companies = await call("/companies")
        company = next(
            (row for row in companies if row["name"] == "Local Development Company"), None
        )
        if company is None:
            company = await call(
                "/companies", {"name": "Local Development Company", "currency": "AZN"}
            )
        parties = await call("/foundation/parties")
        customer = next((row for row in parties if row["name"] == "Local Test Customer"), None)
        if customer is None:
            customer = await call(
                "/foundation/parties", {"party_kind": "organization", "name": "Local Test Customer"}
            )
        person = next((row for row in parties if row["name"] == "Local Test Contact"), None)
        if person is None:
            person = await call(
                "/foundation/parties", {"party_kind": "person", "name": "Local Test Contact"}
            )
        contacts = await call("/crm/contacts")
        if not any(row["display_name"] == "Local Test Contact" for row in contacts):
            await call(
                "/crm/contacts",
                {
                    "display_name": "Local Test Contact",
                    "party_id": person["id"],
                    "account_party_id": customer["id"],
                },
            )
        deals = await call("/crm/deals")
        if not any(row["title"] == "Local Integration Check" for row in deals):
            await call(
                "/crm/deals",
                {
                    "title": "Local Integration Check",
                    "party_id": customer["id"],
                    "expected_value": "1500.000000",
                    "currency": "AZN",
                },
            )
        tickets = await call("/helpdesk/tickets")
        if not any(row["title"] == "Local setup verification" for row in tickets):
            await call(
                "/helpdesk/tickets",
                {
                    "company_id": company["id"],
                    "customer_party_id": customer["id"],
                    "title": "Local setup verification",
                    "description": "Persisted local development record.",
                    "priority": "medium",
                    "source_channel": "web",
                },
            )
        await call("/auth/logout", {})


def initialize(state: Path, port: int = 55432) -> LocalConfig:
    state = state.resolve()
    config = load_config(state, port)
    ensure_postgres(state, config)
    ensure_database(config)
    os.environ.update(environment(state, config))
    get_settings.cache_clear()
    run_migrations(get_settings().database_migrator_url.get_secret_value())
    if not config.setup_complete:

        async def setup() -> None:
            try:
                await seed_workspace(config)
            finally:
                await dispose_engines()

        asyncio.run(setup(), loop_factory=loop_factory)
        config = config.model_copy(update={"setup_complete": True})
        save_config(state, config)
    login = state / "login.json"
    login.write_text(
        json.dumps(
            {
                "url": "http://127.0.0.1:8000/app/",
                "workspace": config.workspace,
                "email": config.email,
                "password": config.password,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if os.name != "nt":
        login.chmod(0o600)
    return config


async def enable_local_projects(config: LocalConfig) -> None:
    """Explicit opt-in upgrade for the dedicated development administrator only."""
    import httpx

    from corebase_core import AuditService
    from corebase_projects import PROJECTS_MANIFEST, PROJECTS_PERMISSIONS

    try:
        settings = get_settings()
        async with maintenance_session(settings) as session:
            row = (
                await session.execute(
                    text(
                        "SELECT r.id, r.tenant_id FROM roles r "
                        "JOIN tenants t ON t.id = r.tenant_id "
                        "WHERE t.slug = :slug AND r.name = 'tenant_admin' AND r.is_system"
                    ),
                    {"slug": config.workspace},
                )
            ).one()
            for permission in PROJECTS_PERMISSIONS:
                await session.execute(
                    text(
                        "INSERT INTO role_permissions (id, tenant_id, role_id, permission) "
                        "SELECT :id, :tenant, :role, CAST(:permission AS varchar) WHERE NOT EXISTS "
                        "(SELECT 1 FROM role_permissions WHERE role_id = :role "
                        "AND permission = CAST(:permission AS varchar))"
                    ),
                    {"id": uuid4(), "tenant": row[1], "role": row[0], "permission": permission},
                )
            await AuditService(session).record(
                tenant_id=row[1],
                actor_type="system",
                actor_id="local-development-operator",
                action="local.projects_access_granted",
                resource_type="role",
                resource_id=str(row[0]),
                context={"permissions": list(PROJECTS_PERMISSIONS)},
            )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_application(["projects"])),
            base_url="http://local-development",
        ) as client:

            async def call(path: str, body: dict[str, Any] | None = None) -> Any:
                response = (
                    await client.get("/api/v1" + path)
                    if body is None
                    else await client.post("/api/v1" + path, json=body)
                )
                if response.status_code not in (200, 201, 204):
                    raise RuntimeError(f"Projects development setup {path}: {response.status_code}")
                return response.json() if response.status_code != 204 else None

            await call(
                "/auth/login",
                {
                    "tenant_slug": config.workspace,
                    "email": config.email,
                    "password": config.password,
                },
            )
            name = str(PROJECTS_MANIFEST["name"])
            record = next((r for r in await call("/modules") if r["name"] == name), None)
            if record is None:
                record = await call("/modules/register", {"manifest": PROJECTS_MANIFEST})
            if record["state"] == "disabled":
                raise RuntimeError("Projects was deliberately disabled; enable it explicitly")
            for state, action in (("registered", "available"), ("available", "install")):
                if record["state"] == state:
                    record = await call(f"/modules/{action}", {"module": name})
            if record["state"] == "installed":
                await call(
                    "/modules/consent/grant",
                    {"module": name, "permissions": list(PROJECTS_PERMISSIONS)},
                )
                await call("/modules/enable", {"module": name})
            await call("/auth/logout", {})
    finally:
        await dispose_engines()


def main() -> None:
    parser = argparse.ArgumentParser(description="Persistent native CoreBase development workspace")
    parser.add_argument("command", choices=("init", "run", "stop-db", "enable-projects"))
    parser.add_argument("--state-dir", type=Path, default=Path(".data/local"))
    parser.add_argument("--database-port", type=int, default=55432)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if get_settings().env == "production":
        parser.error("The local development launcher cannot run in production mode")
    state = args.state_dir.resolve()
    if args.command == "stop-db":
        if not (state / "database.json").exists():
            parser.error("No local development database exists at this path")
        LocalConfig.model_validate_json((state / "database.json").read_text(encoding="utf-8"))
        pg_command("stop", "-D", str(state / "postgres"), "-m", "fast", "-w")
        print("Local development database stopped; data is preserved.")
        return
    config = initialize(state, args.database_port)
    if args.command == "enable-projects":
        asyncio.run(enable_local_projects(config), loop_factory=loop_factory)
    print(f"Persistent local workspace ready. Sign-in details: {state / 'login.json'}")
    if args.command == "run":
        serve("127.0.0.1", args.port)


if __name__ == "__main__":
    main()
