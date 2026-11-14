"""Database engine/session plumbing — ADR-0003, ARCHITECTURE.md §19.

Two connection postures:
- **runtime** (`COREBASE_DATABASE_URL`): `corebase_app` — no BYPASSRLS, no DDL.
- **migrator** (`COREBASE_DATABASE_MIGRATOR_URL`): `corebase_migrator` — the
  only RLS bypass path, used exclusively by migrations and explicitly-named
  maintenance operations (§52: privileged paths are explicit and tested).

Tenant isolation mechanics (§19.2, INV-03):
- every runtime transaction issues ``set_config('corebase.tenant_id', …, true)``
  — transaction-scoped, server-derived only, never from client input;
- missing/invalid tenant context fails closed: RLS predicates see NULL and
  return zero rows; writes additionally fail the ``WITH CHECK`` clause;
- the runtime session layer never touches the migrator URL.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .settings import Settings

_engines: dict[str, AsyncEngine] = {}
_factories: dict[str, async_sessionmaker[AsyncSession]] = {}


def _key(settings: Settings, migrator: bool) -> str:
    url = (settings.database_migrator_url if migrator else settings.database_url).get_secret_value()
    return f"{'migrator' if migrator else 'runtime'}:{url}"


def get_engine(settings: Settings, *, migrator: bool = False) -> AsyncEngine:
    """Return (cached) async engine for the runtime or migrator role."""
    key = _key(settings, migrator)
    if key not in _engines:
        _engines[key] = create_async_engine(
            # psycopg3 async driver (ADR-0017 stack).
            key.split(":", 1)[1].replace("postgresql://", "postgresql+psycopg://"),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=settings.db_pool_recycle,
            pool_pre_ping=True,
            # Session/token timestamps use naive UTC. Never inherit the host's
            # local zone for PostgreSQL now() comparisons or column defaults.
            connect_args={"options": "-c timezone=UTC"},
            future=True,
        )
    return _engines[key]


def get_session_factory(
    settings: Settings, *, migrator: bool = False
) -> async_sessionmaker[AsyncSession]:
    """Return (cached) session factory bound to the requested role."""
    key = _key(settings, migrator)
    if key not in _factories:
        _factories[key] = async_sessionmaker(
            get_engine(settings, migrator=migrator), expire_on_commit=False
        )
    return _factories[key]


@asynccontextmanager
async def tenant_session(
    settings: Settings,
    tenant_id: UUID | None,
    *,
    commit: bool = True,
) -> AsyncIterator[AsyncSession]:
    """Open a runtime transaction bound to a server-derived tenant context.

    ``tenant_id`` MUST originate from the trusted server-side session/security
    context (§50) — never from client-controlled input. ``None`` produces a
    session with **no** tenant context: RLS fails closed (zero rows) and any
    write fails the policy ``WITH CHECK``.

    On clean exit the transaction is committed (single atomic unit of work);
    on error it is rolled back and the exception propagates.
    """
    factory = get_session_factory(settings)
    async with factory() as session:
        if tenant_id is not None:
            # set_config(..., is_local => true) is transaction-scoped: it
            # cannot leak beyond this transaction and cannot be tampered
            # with by client state.
            await session.execute(
                text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                {"tid": str(tenant_id)},
            )
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise
        else:
            if commit:
                await session.commit()


@asynccontextmanager
async def maintenance_session(settings: Settings) -> AsyncIterator[AsyncSession]:
    """EXPLICIT privileged path: migrator role (BYPASSRLS), outside RLS.

    Named ``maintenance_`` precisely so it cannot be confused with the runtime
    path (§52): every privileged use is greppable, code-reviewed, and covered
    by the isolation suite. Never expose tenant data through this path to
    request handling.
    """
    factory = get_session_factory(settings, migrator=True)
    async with factory() as session:
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise
        else:
            await session.commit()


def is_unique_violation(exc: BaseException) -> bool:
    """True when a SQLAlchemy DBAPI error wraps a PostgreSQL UNIQUE violation.

    Narrow classification for duplicate-submission races (H-06): ONLY the
    unique-integrity condition maps to HTTP 409; every other integrity
    failure (FK, not-null, check) must keep its real error semantics instead
    of being blanket-converted to a conflict response.
    """
    from sqlalchemy.exc import DBAPIError

    if not isinstance(exc, DBAPIError):
        return False
    sqlstate = getattr(exc.orig, "sqlstate", None)
    return sqlstate == "23505"


async def dispose_engines() -> None:
    """Dispose cached engines (test/worker shutdown)."""
    for engine in _engines.values():
        await engine.dispose()
    _engines.clear()
    _factories.clear()


__all__ = [
    "dispose_engines",
    "get_engine",
    "get_session_factory",
    "is_unique_violation",
    "maintenance_session",
    "tenant_session",
]
