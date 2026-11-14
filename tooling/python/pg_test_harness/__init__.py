"""Real-PostgreSQL test harness (Phase 1 Exit Gate 1 infrastructure).

Boots an EPHEMERAL PostgreSQL cluster from the ``postgresql-binaries`` wheel
(no Docker required — the feasibility route proven in a previous session),
applies the REAL Alembic migration chain with the migrator role, and
provisions tenants through the REAL bootstrap flow.

Everything here runs against a genuine PostgreSQL server process; nothing is
mocked. The cluster lives under a temp directory and is destroyed on stop.

Windows asyncio note (the interrupted work, now completed): the psycopg async
path requires a selector-based event loop; Windows defaults to ProactorEventLoop,
which cannot serve it. The compatibility boundary is deliberately LOCAL: tests
call :func:`run`, which executes one coroutine on a fresh ``SelectorEventLoop``
(``asyncio.run(..., loop_factory=...)``) and disposes the cached DB engines
*inside that same loop* before it closes. No global loop policy is mutated,
no loop outlives the call, no SQLAlchemy engine is ever reused across loops,
and the behavior is identical on Linux/macOS (where selector loops are already
the default). The PostgreSQL/RLS tests remain fully real — nothing is mocked.
"""

from __future__ import annotations

import asyncio
import secrets
import socket
import subprocess
import threading
import time
from collections.abc import Coroutine
from pathlib import Path
from typing import Any, Protocol, TypeVar
from uuid import UUID

from pydantic import SecretStr

T = TypeVar("T")

PG_BIN: Path | None = None
try:  # pragma: no cover - import guarded so unit-only environments can import the module
    import postgresql_binaries

    _root = Path(postgresql_binaries.__file__).resolve().parent
    for _candidate in sorted(_root.glob("postgresql-*/bin")):
        if (_candidate / "postgres.exe").exists() or (_candidate / "postgres").exists():
            PG_BIN = _candidate
            break
except ImportError:  # pragma: no cover
    PG_BIN = None


def _selector_loop() -> asyncio.AbstractEventLoop:
    """SelectorEventLoop factory — psycopg async cannot run on Windows Proactor.

    Passed as ``loop_factory`` to :func:`asyncio.run` so each call gets a fresh,
    self-closing selector loop. Portability: POSIX already defaults to a selector
    loop, so this changes nothing there; it is not a policy mutation.
    """
    import selectors

    return asyncio.SelectorEventLoop(selectors.SelectSelector())


class ThreadedRunError(RuntimeError):
    """Raised when ``run()`` is invoked from a non-main (worker) thread.

    ``run()`` owns and disposes the process-global engine registry; a threaded
    caller disposing it while other threads are mid-flight parks them forever
    in the event loop's selector wait (no status, no exception — CI #7). The
    failure must be immediate and explicit, never a silent hang.
    """


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run one coroutine to completion and tear down its DB plumbing.

    **MAIN THREAD ONLY.** ``run()`` owns and disposes the process-global
    engine registry; concurrent threaded work sharing that registry is the
    exact defect behind CI #7 (a worker's disposal leaves sibling workers
    parked in the selector loop with no status and no exception). Any worker
    thread must instead create its OWN engine and use :func:`run_isolated`.
    The main-thread ownership invariant is enforced eagerly, before any DB
    plumbing executes, so misuse fails fast and deterministically.

    The coroutine runs on a fresh selector loop (see :func:`_selector_loop`).
    Cached SQLAlchemy engines/factories created during the coroutine are
    disposed *inside the same loop* — an engine pooled on loop X must never be
    reused on loop Y (connections are loop-bound). This keeps every test
    self-contained and leak-free on every platform.
    """
    if threading.current_thread() is not threading.main_thread():
        raise ThreadedRunError(
            "pg_test_harness.run() was called from a worker thread. run() owns "
            "/ disposes the process-global engine registry and must not be used "
            "for threaded concurrent work — a sibling worker's disposal parks "
            "mid-flight workers in the event loop forever (CI #7). Create your "
            "own engine and use pg_test_harness.run_isolated() instead."
        )
    from corebase_core.db import dispose_engines

    async def _runner() -> T:
        try:
            return await coro
        finally:
            await dispose_engines()

    return asyncio.run(_runner(), loop_factory=_selector_loop)


def run_isolated[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run one coroutine on a fresh selector loop WITHOUT the global teardown.

    For multi-threaded concurrency tests: workers that create their OWN
    engines/pools run through this entry point — the process-wide cached
    engine registry must never be disposed from a worker thread while other
    threads are mid-flight. The coroutine owns its plumbing end-to-end.
    """
    return asyncio.run(coro, loop_factory=_selector_loop)


def _run(bin_name: str, *args: str, env: dict[str, str] | None = None, capture: bool = True) -> str:
    if PG_BIN is None:  # pragma: no cover - guarded by pytest skip
        raise RuntimeError("postgresql-binaries wheel is not installed")
    exe = PG_BIN / bin_name
    proc = subprocess.run(
        [str(exe), *args],
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.PIPE if capture else subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"{bin_name} failed: {proc.stderr or proc.stdout}")
    return proc.stdout or ""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class PostgresCluster:
    """One ephemeral PostgreSQL cluster (initdb → start → roles → stop)."""

    def __init__(self) -> None:
        self._data_dir: Path | None = None
        self._port: int = 0
        self._proc: subprocess.Popen[bytes] | None = None
        self._windows_ctl_started = False
        self._super_password = "pgtest_" + secrets.token_hex(8)

    @property
    def port(self) -> int:
        return self._port

    def start(self) -> None:
        if PG_BIN is None:
            raise RuntimeError("postgresql-binaries wheel is not installed")
        import os
        import tempfile

        self._data_dir = Path(tempfile.mkdtemp(prefix="corebase_pg_"))
        from corebase_core import grant_native_owner_access

        grant_native_owner_access(self._data_dir)
        env = os.environ.copy()
        env["PGUSER"] = "postgres"
        env["PGPASSWORD"] = self._super_password

        # initdb: local trust auth (loopback-only, ephemeral test cluster).
        _run(
            "initdb.exe" if (PG_BIN / "initdb.exe").exists() else "initdb",
            "-D",
            str(self._data_dir),
            "-U",
            "postgres",
            "-A",
            "trust",
            "-E",
            "UTF8",
            "--no-instructions",
            env=env,
        )
        grant_native_owner_access(self._data_dir, recursive=True)
        self._port = _free_port()
        if os.name == "nt":
            # pg_ctl creates PostgreSQL with its restricted Windows token;
            # directly spawning postgres fails on elevated CI accounts.
            _run(
                "pg_ctl.exe",
                "start",
                "-D",
                str(self._data_dir),
                "-l",
                str(self._data_dir / "pg.log"),
                "-o",
                f"-p {self._port} -h 127.0.0.1 -c fsync=off "
                "-c synchronous_commit=off -c full_page_writes=off",
                "-w",
                capture=False,
            )
            self._windows_ctl_started = True
            self._wait_ready()
            return
        log_file = (self._data_dir / "pg.log").open("wb")
        exe = PG_BIN / ("postgres.exe" if (PG_BIN / "postgres.exe").exists() else "postgres")
        self._proc = subprocess.Popen(
            [
                str(exe),
                "-D",
                str(self._data_dir),
                "-p",
                str(self._port),
                "-h",
                "127.0.0.1",
                "-c",
                "fsync=off",
                "-c",
                "synchronous_commit=off",
                "-c",
                "full_page_writes=off",
                "-c",
                "listen_addresses=127.0.0.1",
            ],
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        self._wait_ready()

    def _wait_ready(self, timeout: float = 30.0) -> None:
        if PG_BIN is None:  # pragma: no cover
            raise RuntimeError("postgresql-binaries wheel is not installed")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                log = self._data_dir / "pg.log" if self._data_dir else None
                detail = log.read_text(errors="replace")[-4000:] if log and log.exists() else ""
                raise RuntimeError(f"postgres exited during startup: {detail}")
            try:
                with socket.create_connection(("127.0.0.1", self._port), timeout=1):
                    return
            except OSError:
                time.sleep(0.15)
        raise RuntimeError("postgres did not become ready in time")  # pragma: no cover

    def psql(self, sql: str, *, db: str = "postgres", user: str = "postgres") -> str:
        """Run SQL as the superuser via psql (bootstrap/maintenance only)."""
        if PG_BIN is None:  # pragma: no cover
            raise RuntimeError("postgresql-binaries wheel is not installed")
        import os

        env = os.environ.copy()
        env["PGPASSWORD"] = self._super_password
        env["PGUSER"] = user
        env["PGHOST"] = "127.0.0.1"
        env["PGPORT"] = str(self._port)
        env["PGDATABASE"] = db
        psql = PG_BIN / ("psql.exe" if (PG_BIN / "psql.exe").exists() else "psql")
        proc = subprocess.run(
            [str(psql), "-w", "-v", "ON_ERROR_STOP=1", "-q", "-c", sql],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"psql failed: {proc.stderr or proc.stdout}")
        return proc.stdout

    def stop(self) -> None:
        if self._windows_ctl_started and self._data_dir is not None:
            _run("pg_ctl.exe", "stop", "-D", str(self._data_dir), "-m", "fast", "-w", capture=False)
            self._windows_ctl_started = False
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=15)
            except subprocess.TimeoutExpired:  # pragma: no cover
                self._proc.kill()
            self._proc = None
        # Temp dirs are left for the OS to reclaim on Windows (file locks);
        # they live under %TEMP% and vanish on reboot.


class TenantDatabase:
    """A migrated database with the two runtime roles, ready for tests."""

    def __init__(self, cluster: PostgresCluster, dbname: str) -> None:
        self.cluster = cluster
        self.dbname = dbname
        self.app_dsn = f"postgresql://corebase_app:corebase_dev@127.0.0.1:{cluster.port}/{dbname}"
        self.migrator_dsn = (
            f"postgresql://corebase_migrator:corebase_dev@127.0.0.1:{cluster.port}/{dbname}"
        )

    @classmethod
    def create(cls, cluster: PostgresCluster, dbname: str) -> TenantDatabase:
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
        # Runtime posture: no superuser powers, no RLS bypass — ever.
        cluster.psql("ALTER ROLE corebase_app NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
        cluster.psql(f"GRANT CONNECT ON DATABASE {dbname} TO corebase_app, corebase_migrator")
        # PostgreSQL 15+ defaults: `public` schema is not writable by ordinary
        # roles. The migrator is the single DDL path, so it gets CREATE (the
        # production bootstrap in docker/postgres/init mirrors this posture).
        cluster.psql(f"GRANT CREATE ON DATABASE {dbname} TO corebase_migrator")
        cluster.psql("GRANT USAGE, CREATE ON SCHEMA public TO corebase_migrator", db=dbname)
        db = cls(cluster, dbname)
        # THE REAL MIGRATION CHAIN — run as the migrator role only.
        from corebase_core.migrations.runner import run_migrations

        run_migrations(url=db.migrator_dsn)
        return db


class TenantDatabaseSpec(Protocol):
    """Structural DSN pair any provisionable database must expose.

    ``TenantDatabase`` implements it; test shims bound to environment-
    configured URLs satisfy it without inheriting anything.
    """

    app_dsn: str
    migrator_dsn: str


def provision_tenant_in_database(
    db: TenantDatabaseSpec,
    *,
    name: str,
    slug: str,
    admin_email: str,
    admin_password: str,
) -> UUID:
    """Provision a tenant through the REAL maintenance path + bootstrap flow.

    Returns the new tenant id. Runs via :func:`run` (fresh selector loop,
    engines disposed inside it — see module docstring).
    """
    from corebase_core.bootstrap import provision_tenant
    from corebase_core.db import maintenance_session
    from corebase_core.settings import Settings

    settings = Settings(
        database_url=SecretStr(db.app_dsn),
        database_migrator_url=SecretStr(db.migrator_dsn),
        env="test",
    )

    async def _provision() -> UUID:
        async with maintenance_session(settings) as session:
            tenant_id, _role_id, _user_id = await provision_tenant(
                session,
                name=name,
                slug=slug,
                admin_email=admin_email,
                admin_name=f"{name} Admin",
                admin_password=SecretStr(admin_password),
            )
            return tenant_id

    return run(_provision())


__all__ = [
    "PostgresCluster",
    "TenantDatabase",
    "TenantDatabaseSpec",
    "ThreadedRunError",
    "provision_tenant_in_database",
    "run",
    "run_isolated",
]
