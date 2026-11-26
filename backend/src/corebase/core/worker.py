"""PostgreSQL transactional outbox worker (FOR UPDATE SKIP LOCKED + exponential backoff)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_session_factory, set_tenant_context
from corebase.core.models import OutboxEvent, Tenant

logger = logging.getLogger("corebase.worker")

EventHandler = Callable[[AsyncSession, OutboxEvent], Awaitable[None]]

MAX_ATTEMPTS = 5


async def process_tenant_outbox_batch(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    handlers: dict[str, EventHandler],
    batch_size: int = 20,
) -> int:
    """Claim and process pending outbox events for one tenant under forced RLS."""
    await set_tenant_context(session, tenant_id)
    now = datetime.now(UTC)

    events = list(
        (
            await session.scalars(
                select(OutboxEvent)
                .where(
                    OutboxEvent.status == "pending",
                    OutboxEvent.available_at <= now,
                )
                .order_by(OutboxEvent.created_at.asc())
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    if not events:
        return 0

    processed = 0
    for ev in events:
        handler = handlers.get(ev.event_type)
        ev.attempts += 1
        if handler is None:
            ev.status = "done"
            ev.processed_at = now
            processed += 1
            continue
        try:
            await handler(session, ev)
            ev.status = "done"
            ev.processed_at = datetime.now(UTC)
            processed += 1
        except Exception:
            logger.exception("Outbox handler failed for event %s (%s)", ev.id, ev.event_type)
            if ev.attempts >= MAX_ATTEMPTS:
                ev.status = "failed"
            else:
                backoff_secs = min(300, 2**ev.attempts)
                ev.available_at = datetime.now(UTC) + timedelta(seconds=backoff_secs)
                ev.status = "pending"

    await session.commit()
    return processed


async def run_worker_once(handlers: dict[str, EventHandler]) -> int:
    """Process one outbox round across all active tenants."""
    factory = get_session_factory()
    async with factory() as session:
        tenant_ids = list(
            (await session.scalars(select(Tenant.id).where(Tenant.is_active.is_(True)))).all()
        )
    total = 0
    for tid in tenant_ids:
        async with factory() as session:
            total += await process_tenant_outbox_batch(session, tenant_id=tid, handlers=handlers)
    return total


async def worker_loop(handlers: dict[str, EventHandler], poll_interval: float = 2.0) -> None:
    """Continuous background loop for ``corebase-worker.service``."""
    logger.info("CoreBase outbox worker started (poll=%.1fs)", poll_interval)
    while True:
        count = await run_worker_once(handlers)
        await asyncio.sleep(0.2 if count > 0 else poll_interval)
