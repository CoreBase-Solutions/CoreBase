"""PostgreSQL transactional outbox worker using FOR UPDATE SKIP LOCKED."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_session_factory, set_tenant_context
from corebase.core.mailer import OutboundEmail, get_mailer
from corebase.core.models import OutboxEvent, Tenant

logger = logging.getLogger("corebase.worker")

EventHandler = Callable[[AsyncSession, OutboxEvent], Awaitable[None]]

MAX_ATTEMPTS = 5


async def _handle_email_send(_session: AsyncSession, ev: OutboxEvent) -> None:
    payload = ev.payload
    to_addr = str(payload.get("to") or "").strip()
    subject = str(payload.get("subject") or "CoreBase Notification").strip()
    body_text = str(payload.get("body_text") or payload.get("body") or "")
    if not to_addr:
        raise ValueError("Outbox email.send payload requires a non-empty 'to' address.")
    mailer = get_mailer()
    await asyncio.to_thread(
        mailer.send,
        OutboundEmail(to=to_addr, subject=subject, body_text=body_text),
    )


def default_handlers() -> dict[str, EventHandler]:
    """Return built-in outbox handlers for the CoreBase worker daemon."""
    return {
        "email.send": _handle_email_send,
    }


async def process_tenant_outbox_batch(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    handlers: dict[str, EventHandler],
    batch_size: int = 25,
) -> int:
    """Claim and process up to ``batch_size`` due outbox events for one tenant."""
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
            logger.warning(
                "No registered outbox handler for event %s (%s); dead-lettering as failed.",
                ev.id,
                ev.event_type,
            )
            ev.status = "failed"
            ev.processed_at = datetime.now(UTC)
            continue
        try:
            async with session.begin_nested():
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
    consecutive_errors = 0
    while True:
        try:
            count = await run_worker_once(handlers)
            consecutive_errors = 0
            await asyncio.sleep(0.2 if count > 0 else poll_interval)
        except asyncio.CancelledError:
            raise
        except Exception:
            consecutive_errors += 1
            backoff = min(30.0, poll_interval * (2 ** min(consecutive_errors, 4)))
            logger.exception("Outbox worker iteration failed; retrying in %.1fs", backoff)
            await asyncio.sleep(backoff)
