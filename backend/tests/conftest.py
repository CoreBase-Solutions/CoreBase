"""Pytest fixtures backed by an ephemeral real PostgreSQL 16 cluster."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.app.main import create_app
from corebase.core.config import clear_settings_cache
from corebase.core.db import configure_windows_event_loop, dispose_engines, get_session_factory
from corebase.core.middleware import login_rate_limiter
from tests.pg_harness import EphemeralPostgres, boot_ephemeral_postgres

configure_windows_event_loop()


@pytest.fixture(scope="session")
def pg_cluster() -> Iterator[EphemeralPostgres]:
    cluster = boot_ephemeral_postgres()
    try:
        yield cluster
    finally:
        cluster.stop()


@pytest_asyncio.fixture(autouse=True)
async def _configure_env(
    monkeypatch: pytest.MonkeyPatch,
    pg_cluster: EphemeralPostgres,
) -> AsyncIterator[None]:
    monkeypatch.setenv("COREBASE_ENV", "test")
    monkeypatch.setenv("COREBASE_DATABASE_URL", pg_cluster.app_url)
    monkeypatch.setenv("COREBASE_DATABASE_MIGRATOR_URL", pg_cluster.migrator_url)
    clear_settings_cache()
    login_rate_limiter.reset()
    await dispose_engines()
    yield
    await dispose_engines()
    login_rate_limiter.reset()
    clear_settings_cache()


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    factory = get_session_factory()
    async with factory() as session:
        yield session


@pytest_asyncio.fixture
async def api_client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
