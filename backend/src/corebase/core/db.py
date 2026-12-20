"""Async PostgreSQL engine, session management, and fail-closed RLS helpers."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from corebase.core.config import Settings, get_settings


def configure_windows_event_loop() -> None:
    """Use SelectorEventLoop on Windows so psycopg 3 async works out of the box."""
    if sys.platform == "win32":
        policy_cls = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
        if policy_cls is not None:
            asyncio.set_event_loop_policy(policy_cls())


class Base(DeclarativeBase):
    """Shared declarative base for CoreBase SQLAlchemy models."""


_engines: dict[str, AsyncEngine] = {}
_factories: dict[str, async_sessionmaker[AsyncSession]] = {}


def get_engine(settings: Settings | None = None) -> AsyncEngine:
    cfg = settings or get_settings()
    url = cfg.app_sqlalchemy_url
    engine = _engines.get(url)
    if engine is None:
        engine = create_async_engine(
            url,
            pool_size=cfg.db_pool_size,
            max_overflow=cfg.db_max_overflow,
            pool_pre_ping=True,
        )
        _engines[url] = engine
    return engine


def get_session_factory(settings: Settings | None = None) -> async_sessionmaker[AsyncSession]:
    cfg = settings or get_settings()
    url = cfg.app_sqlalchemy_url
    factory = _factories.get(url)
    if factory is None:
        factory = async_sessionmaker(
            bind=get_engine(cfg),
            expire_on_commit=False,
            autoflush=False,
        )
        _factories[url] = factory
    return factory


def get_migrator_session_factory(
    settings: Settings | None = None,
) -> async_sessionmaker[AsyncSession]:
    """Session factory for privileged operator CLI provisioning (uses migrator role)."""
    cfg = settings or get_settings()
    url = cfg.migrator_sqlalchemy_url
    factory = _factories.get(url)
    if factory is None:
        engine = _engines.get(url)
        if engine is None:
            engine = create_async_engine(
                url,
                pool_size=2,
                max_overflow=2,
                pool_pre_ping=True,
            )
            _engines[url] = engine
        factory = async_sessionmaker(
            bind=engine,
            expire_on_commit=False,
            autoflush=False,
        )
        _factories[url] = factory
    return factory


async def dispose_engines() -> None:
    """Dispose all cached async engines (used on shutdown and between tests)."""
    for engine in _engines.values():
        await engine.dispose()
    _engines.clear()
    _factories.clear()


async def get_db() -> AsyncIterator[AsyncSession]:
    """Yield one database session per HTTP request."""
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def set_tenant_context(session: AsyncSession, tenant_id: UUID) -> None:
    """Bind the current PostgreSQL transaction to a single tenant for RLS.

    Uses ``set_config(..., is_local=true)`` so the setting cannot leak across
    pooled connections after the transaction commits or rolls back, and clears
    the ORM identity map so cached rows cannot leak across tenant switches.
    """
    session.expunge_all()
    await session.execute(
        text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )


async def clear_tenant_context(session: AsyncSession) -> None:
    """Explicitly clear ``app.tenant_id`` inside the current transaction."""
    session.expunge_all()
    await session.execute(text("SELECT set_config('app.tenant_id', '', true)"))
