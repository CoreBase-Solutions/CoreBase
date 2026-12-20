"""Zero-Docker local development launcher backed by embedded PostgreSQL 16.

Usage (from backend/):
    uv run python scripts/dev_server.py
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache
from corebase.core.db import (
    configure_windows_event_loop,
    dispose_engines,
    get_session_factory,
    set_tenant_context,
)
from corebase.core.models import Role, RoleAssignment, Tenant, TenantModule, User
from corebase.core.security import hash_password
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.crm import CRM_PERMISSIONS
from corebase.modules.education import EDUCATION_PERMISSIONS
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS
from corebase.modules.sales import SALES_PERMISSIONS

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DATA_ROOT = REPO_ROOT / ".data" / "dev-pg"
ROLES_SQL = REPO_ROOT / "docker" / "postgres" / "init" / "01-roles.sql"
PG_PORT = 55432


def _pg_bin() -> Path:
    import pgserver

    return Path(pgserver.__file__).resolve().parent / "pginstall" / "bin"


def _ensure_postgres() -> tuple[str, str]:
    pg_bin = _pg_bin()
    data_dir = DATA_ROOT / "data"
    sock_dir = DATA_ROOT / "sock"
    sock_dir.mkdir(parents=True, exist_ok=True)

    initdb = str(pg_bin / "initdb")
    pg_ctl = str(pg_bin / "pg_ctl")
    psql = str(pg_bin / "psql")

    first_boot = not (data_dir / "PG_VERSION").exists()
    if first_boot:
        if data_dir.exists():
            shutil.rmtree(data_dir)
        subprocess.run(
            [initdb, "-D", str(data_dir), "-U", "postgres", "--auth=trust", "-E", "UTF8"],
            check=True,
        )

    status = subprocess.run([pg_ctl, "-D", str(data_dir), "status"], capture_output=True)
    if status.returncode != 0:
        pg_opts = (
            f"-h 127.0.0.1 -p {PG_PORT}"
            if sys.platform == "win32"
            else f"-h 127.0.0.1 -p {PG_PORT} -k {sock_dir}"
        )
        subprocess.run(
            [
                pg_ctl,
                "-D",
                str(data_dir),
                "-o",
                pg_opts,
                "-l",
                str(DATA_ROOT / "postgres.log"),
                "-w",
                "start",
            ],
            check=True,
        )

    if first_boot:
        subprocess.run(
            [
                psql,
                "-h",
                "127.0.0.1",
                "-p",
                str(PG_PORT),
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "CREATE DATABASE corebase;",
            ],
            check=True,
        )
        subprocess.run(
            [
                psql,
                "-h",
                "127.0.0.1",
                "-p",
                str(PG_PORT),
                "-U",
                "postgres",
                "-d",
                "corebase",
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                str(ROLES_SQL),
            ],
            check=True,
        )

    app_url = f"postgresql://corebase_app:corebase_dev@127.0.0.1:{PG_PORT}/corebase"
    migrator_url = f"postgresql://corebase_migrator:corebase_dev@127.0.0.1:{PG_PORT}/corebase"

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option(
        "sqlalchemy.url",
        "postgresql+psycopg://" + migrator_url.removeprefix("postgresql://"),
    )
    command.upgrade(cfg, "head")
    return app_url, migrator_url


async def _seed_demo_tenant() -> None:
    factory = get_session_factory()
    async with factory() as session:
        existing = await session.scalar(select(Tenant).where(Tenant.slug == "demo"))
        if existing is None:
            prov = await provision_tenant(
                session,
                slug="demo",
                tenant_name="CoreBase Demo MMC",
                admin_email="admin@corebase.local",
                admin_password="Admin1234!",
                admin_name="Shaeeg",
                company_code="HQ",
                company_name="CoreBase Demo MMC",
                enable_modules={
                    "crm": CRM_PERMISSIONS,
                    "sales": SALES_PERMISSIONS,
                    "invoicing": INVOICING_PERMISSIONS,
                    "inventory": INVENTORY_PERMISSIONS,
                    "purchase": PURCHASE_PERMISSIONS,
                    "accounting": ACCOUNTING_PERMISSIONS,
                    "education": EDUCATION_PERMISSIONS,
                },
            )
            tenant_id = prov.tenant.id
            print("Seeded demo workspace: admin@corebase.local / Admin1234! (slug: demo)")
        else:
            tenant_id = existing.id

        await set_tenant_context(session, tenant_id)
        # Ensure newly added modules (e.g. education) are active & consented on existing dev tenants
        existing_edu = await session.scalar(
            select(TenantModule).where(TenantModule.module_key == "education")
        )
        edu_perms = sorted(set(EDUCATION_PERMISSIONS))
        if existing_edu is None:
            from corebase.core.models import RolePermission

            session.add(
                TenantModule(
                    tenant_id=tenant_id,
                    module_key="education",
                    is_enabled=True,
                    consented_permissions=edu_perms,
                )
            )
            admin_role_edu = await session.scalar(select(Role).where(Role.name == "Tenant Admin"))
            if admin_role_edu is not None:
                for perm in edu_perms:
                    session.add(
                        RolePermission(
                            tenant_id=tenant_id, role_id=admin_role_edu.id, permission_key=perm
                        )
                    )
            await session.commit()
            await set_tenant_context(session, tenant_id)
        elif not existing_edu.consented_permissions:
            existing_edu.is_enabled = True
            existing_edu.consented_permissions = edu_perms
            await session.commit()
            await set_tenant_context(session, tenant_id)

        existing_rev = await session.scalar(
            select(User).where(User.email == "reviewer@corebase.local")
        )
        if existing_rev is None:
            admin_role = await session.scalar(select(Role).where(Role.name == "Tenant Admin"))
            if admin_role is not None:
                reviewer = User(
                    tenant_id=tenant_id,
                    email="reviewer@corebase.local",
                    display_name="Reviewer",
                    password_hash=hash_password("Reviewer1234!"),
                )
                session.add(reviewer)
                await session.flush()
                session.add(
                    RoleAssignment(
                        tenant_id=tenant_id,
                        user_id=reviewer.id,
                        role_id=admin_role.id,
                        scope_type="tenant",
                    )
                )
                await session.commit()
                print("Seeded reviewer user:  reviewer@corebase.local / Reviewer1234!")
    await dispose_engines()


def main() -> None:
    configure_windows_event_loop()
    app_url, migrator_url = _ensure_postgres()
    os.environ["COREBASE_DATABASE_URL"] = app_url
    os.environ["COREBASE_DATABASE_MIGRATOR_URL"] = migrator_url
    os.environ.setdefault("COREBASE_WEB_CLIENT_DIR", str(REPO_ROOT / "frontend" / "dist"))
    clear_settings_cache()

    asyncio.run(_seed_demo_tenant())
    print("CoreBase dev server ready at http://127.0.0.1:8000 (API docs: /docs)")
    loop = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto"
    uvicorn.run(
        "corebase.app.main:create_app",
        factory=True,
        host="127.0.0.1",
        port=8000,
        loop=loop,
    )


if __name__ == "__main__":
    main()
