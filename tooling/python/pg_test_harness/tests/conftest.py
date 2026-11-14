"""Shared fixtures for the real-PostgreSQL Phase 1 gate suites.

One ephemeral cluster per pytest session; the REAL Alembic chain is applied
once per database; tenants are provisioned through the REAL bootstrap flow.
Nothing here is mocked (§5: no mocks/SQLite/SQL-string inspection).

API tests drive the ASGI app directly (httpx ASGITransport). Because no
asyncio test plugin is installed, each request runs through
``pg_test_harness.run``: a fresh selector loop per request with cached engines
disposed *inside* that loop — engines are never reused across loops, and no
global loop policy is touched (portable Windows/POSIX behavior).
"""

from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import Coroutine, Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)


def make_settings(tenant_db: Any) -> Any:
    """Settings bound to the ephemeral cluster (explicit — never env-defaults)."""
    from corebase_core.settings import Settings

    return Settings(
        database_url=tenant_db.app_dsn,
        database_migrator_url=tenant_db.migrator_dsn,
        env="test",
    )


def run_coro(coro: Coroutine[Any, Any, Any]) -> Any:
    """Run one API coroutine on a fresh selector loop (engines disposed inside)."""
    from pg_test_harness import run

    return run(coro)


@dataclass
class TenantAccount:
    """A provisioned tenant + its admin credentials (for API logins)."""

    tenant_id: Any
    slug: str
    admin_email: str
    admin_password: str


class _EnvDB:
    """TenantDatabase-shaped shim bound to the env-configured URLs."""

    def __init__(self) -> None:
        self.app_dsn = os.environ["COREBASE_DATABASE_URL"]
        self.migrator_dsn = os.environ["COREBASE_DATABASE_MIGRATOR_URL"]


def provision_account(label: str) -> TenantAccount:
    """Provision a tenant through the REAL bootstrap and capture credentials."""
    from pg_test_harness import provision_tenant_in_database

    suffix = uuid.uuid4().hex[:8]
    tenant_id = provision_tenant_in_database(
        _EnvDB(),
        name=f"{label} {suffix}",
        slug=f"{label}-{suffix}",
        admin_email=f"admin-{suffix}@{label}.test",
        admin_password="correct-horse-1",
    )
    return TenantAccount(
        tenant_id=tenant_id,
        slug=f"{label}-{suffix}",
        admin_email=f"admin-{suffix}@{label}.test",
        admin_password="correct-horse-1",
    )


def clear_cookies_of(client: SyncApi) -> None:
    """Drop any auto-persisted cookies (V-02 contract: a Bearer request must
    not silently carry a stale session cookie from a previous login)."""
    client.clear_cookies()


def seed_user(
    tenant_id: Any,
    *,
    email: str,
    password: str,
    display_name: str,
    permissions: tuple[str, ...] = (),
) -> str:
    """Seed a user with an EXPLICIT permission set through the maintenance
    path (white-box test seeding only — mirrors bootstrap semantics: nothing
    is granted implicitly). Returns the user id."""
    import uuid as _uuid

    from corebase_core.db import maintenance_session
    from corebase_core.identity import hash_password
    from corebase_core.settings import Settings

    user_id = _uuid.uuid4()
    role_id = _uuid.uuid4()

    async def _seed() -> None:
        from sqlalchemy import text

        settings = Settings(
            database_url=os.environ["COREBASE_DATABASE_URL"],
            database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
            env="test",
        )
        async with maintenance_session(settings) as session:
            await session.execute(
                text(
                    "INSERT INTO users (id, tenant_id, email, display_name, password_hash)"
                    " VALUES (:id, :tid, :email, :name, :hash)"
                ),
                {
                    "id": str(user_id),
                    "tid": str(tenant_id),
                    "email": email,
                    "name": display_name,
                    "hash": hash_password(password),
                },
            )
            await session.execute(
                text(
                    "INSERT INTO roles (id, tenant_id, name, description, is_system)"
                    " VALUES (:id, :tid, :name, 'test role', false)"
                ),
                {"id": str(role_id), "tid": str(tenant_id), "name": f"role-{user_id.hex[:8]}"},
            )
            for permission in permissions:
                await session.execute(
                    text(
                        "INSERT INTO role_permissions (id, tenant_id, role_id, permission)"
                        " VALUES (:id, :tid, :rid, :perm)"
                    ),
                    {
                        "id": str(_uuid.uuid4()),
                        "tid": str(tenant_id),
                        "rid": str(role_id),
                        "perm": permission,
                    },
                )
            await session.execute(
                text(
                    "INSERT INTO user_roles (id, tenant_id, user_id, role_id)"
                    " VALUES (:id, :tid, :uid, :rid)"
                ),
                {
                    "id": str(_uuid.uuid4()),
                    "tid": str(tenant_id),
                    "uid": str(user_id),
                    "rid": str(role_id),
                },
            )

    run_coro(_seed())
    return str(user_id)


def login_token(client: SyncApi, slug: str, email: str, password: str) -> str:
    """Login through the REAL /auth/login route; return the Bearer token.

    The route also sets a session cookie; a pure API client carries ONLY the
    Bearer token, so the cookie jar is cleared after extracting the token.
    (Under the V-02 fail-closed contract a request presenting BOTH a Bearer
    and a cookie from DIFFERENT logins is correctly rejected — the shared
    harness client must not accumulate stale cookies across logins.)"""
    response = client.post(
        "/api/v1/auth/login",
        json={"tenant_slug": slug, "email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    token = str(response.json()["token"])
    client.clear_cookies()
    return token


class SyncApi:
    """Synchronous facade over the ASGI app: one selector loop per request.

    Each request runs via :func:`pg_test_harness.run` — a fresh selector loop
    with cached engines disposed inside it. No asyncio test plugin needed;
    portable on Windows (Proactor default) and POSIX alike.
    """

    def __init__(self, client: Any) -> None:
        self._client = client
        self.csrf_token: str | None = None

    def post(self, url: str, **kwargs: Any) -> Any:
        return run_coro(self._client.post(url, **kwargs))

    def get(self, url: str, **kwargs: Any) -> Any:
        return run_coro(self._client.get(url, **kwargs))

    def put(self, url: str, **kwargs: Any) -> Any:
        return run_coro(self._client.put(url, **kwargs))

    def patch(self, url: str, **kwargs: Any) -> Any:
        return run_coro(self._client.patch(url, **kwargs))

    def delete(self, url: str, **kwargs: Any) -> Any:
        return run_coro(self._client.delete(url, **kwargs))

    def aclose(self) -> None:
        run_coro(self._client.aclose())

    def clear_cookies(self) -> None:
        # httpx Cookies.clear() is synchronous — no loop required.
        self._client.cookies.clear()


def fetch_csrf_token(web: SyncApi) -> str:
    """Render an authenticated web page and extract its CSRF token (H-02).

    Mirrors the browser contract: a server-rendered form embeds the token
    bound to the presented session; state-changing web POSTs must echo it.
    """
    import re

    # "/" (the shell) renders for ANY authenticated session and embeds the
    # session-bound token in its logout form — permission-independent.
    response = web.get("/")
    assert response.status_code == 200, response.text
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
    assert match, "no CSRF token found in rendered form"
    token = match.group(1)
    web.csrf_token = token
    return token


def make_api_client() -> SyncApi:
    """Build a sync facade over the ASGI app (httpx ASGITransport, no socket)."""

    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient

        from corebase_core.api.app import create_app

        transport = ASGITransport(app=create_app())
        return AsyncClient(transport=transport, base_url="http://testserver")

    return SyncApi(run_coro(_make()))


@pytest.fixture(scope="session")
def pg_cluster() -> Iterator[Any]:
    from pg_test_harness import PostgresCluster

    cluster = PostgresCluster()
    cluster.start()
    yield cluster
    cluster.stop()


@pytest.fixture(scope="session")
def tenant_db(pg_cluster: Any) -> Iterator[Any]:
    from pg_test_harness import TenantDatabase

    yield TenantDatabase.create(pg_cluster, "corebase_gate1")


@pytest.fixture(scope="session")
def tenants(tenant_db: Any) -> Iterator[tuple[Any, Any]]:
    """Two provisioned tenants (REAL bootstrap path) with distinct admins."""
    from pg_test_harness import provision_tenant_in_database

    suffix = uuid.uuid4().hex[:8]
    a = provision_tenant_in_database(
        tenant_db,
        name=f"Tenant A {suffix}",
        slug=f"tenant-a-{suffix}",
        admin_email=f"admin-a-{suffix}@tenanta.test",
        admin_password="correct-horse-a-1",
    )
    b = provision_tenant_in_database(
        tenant_db,
        name=f"Tenant B {suffix}",
        slug=f"tenant-b-{suffix}",
        admin_email=f"admin-b-{suffix}@tenantb.test",
        admin_password="correct-horse-b-1",
    )
    yield a, b


@pytest.fixture(scope="package", autouse=True)
def api_env(tenant_db: Any) -> Iterator[dict[str, Any]]:
    """Point the app's cached settings at the ephemeral cluster (all gate suites).

    Autouse within this package: provisioning helpers and API tests both resolve
    DSNs from COREBASE_* env vars at call time, so the override must always be
    active while the ephemeral cluster lives.

    Environment hygiene (QA-F-LOW-2b remediation): the fixture is
    PACKAGE-scoped — it finalizes when THIS package's tests finish, so its
    environment overrides can never leak into other packages' tests
    regardless of collection order (the QA-reported leak was a session-
    scoped fixture outliving its package). The overrides use a PRIVATE
    ``MonkeyPatch`` instance (a package-scoped fixture cannot inject the
    function-scoped ``monkeypatch`` fixture — ScopeMismatch), finalized in
    the finally block: strict scoped save/restore as defense in depth.
    A regression test pins the before/during/after environment contract,
    so no other package's test correctness may depend on fixture ordering.
    """
    monkeypatch = pytest.MonkeyPatch()
    keys = (
        "COREBASE_DATABASE_URL",
        "COREBASE_DATABASE_MIGRATOR_URL",
        "COREBASE_STORAGE_LOCAL_ROOT",
        "COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS",
    )
    old = {k: os.environ.get(k) for k in keys}
    storage_root = tempfile.mkdtemp(prefix="corebase_storage_")
    monkeypatch.setenv("COREBASE_DATABASE_URL", tenant_db.app_dsn)
    monkeypatch.setenv("COREBASE_DATABASE_MIGRATOR_URL", tenant_db.migrator_dsn)
    monkeypatch.setenv("COREBASE_STORAGE_LOCAL_ROOT", storage_root)
    # The webhook gates deliver to a REAL loopback HTTP consumer (§30 exit
    # criterion); the SSRF-default-deny posture admits loopback HTTP only
    # behind this explicit test-environment flag. The override lives ONLY
    # inside this fixture's scope (QA-F-LOW-2b hygiene): finalization
    # restores the pre-fixture value exactly (set-then-vanished stays
    # vanished), so no later package can observe the flag merely because
    # this package ran.
    monkeypatch.setenv("COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS", "true")
    from corebase_core.settings import get_settings

    get_settings.cache_clear()
    try:
        yield {
            "storage_root": storage_root,
            "app_dsn": tenant_db.app_dsn,
            "migrator_dsn": tenant_db.migrator_dsn,
            "env_snapshot_before": old,
        }
    finally:
        # Undo the env overrides AND clear the settings cache: the cache is
        # a PROCESS-GLOBAL lru_cache seeded from those env values — without
        # the explicit clear the first post-fixture consumer would inherit
        # this package's pinned settings. Restore the exact
        # before/during/after environment contract (QA-F-LOW-2b).
        get_settings.cache_clear()
        monkeypatch.undo()
