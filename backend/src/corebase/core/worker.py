"""PostgreSQL transactional outbox worker with decoupled I/O and graceful shutdown."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_session_factory, set_tenant_context
from corebase.core.mailer import OutboundEmail, get_mailer
from corebase.core.models import OutboxEvent, Tenant
from corebase.core.webhooks import validate_webhook_target_url

logger = logging.getLogger("corebase.worker")

EventHandler = Callable[[AsyncSession, OutboxEvent], Awaitable[None]]

MAX_ATTEMPTS = 5
_PROCESSING_TIMEOUT_MINUTES = 10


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


async def _handle_webhook_deliver(_session: AsyncSession, ev: OutboxEvent) -> None:
    """Deliver a signed HMAC-SHA256 outbound webhook event with strict SSRF protection."""
    payload = ev.payload
    url = validate_webhook_target_url(str(payload.get("url") or ""))
    sig = str(payload.get("signature") or "").strip()
    body_obj = payload.get("body")
    body_bytes = json.dumps(body_obj if body_obj is not None else {}, sort_keys=True).encode()
    event_name = str(body_obj.get("event") if isinstance(body_obj, dict) else ev.event_type)
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "CoreBase-Webhook/2.0",
        "X-CoreBase-Event": event_name,
        "X-CoreBase-Delivery": str(ev.id),
    }
    if sig:
        headers["X-CoreBase-Signature"] = f"sha256={sig}"

    async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
        resp = await client.post(url, content=body_bytes, headers=headers)
        resp.raise_for_status()


def default_handlers() -> dict[str, EventHandler]:
    """Return built-in outbox handlers for the CoreBase worker daemon."""
    return {
        "email.send": _handle_email_send,
        "webhook.deliver": _handle_webhook_deliver,
    }


async def process_tenant_outbox_batch(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    handlers: dict[str, EventHandler],
    batch_size: int = 25,
) -> int:
    """Claim, execute outside row-lock transactions, and finalize due outbox events."""
    await set_tenant_context(session, tenant_id)
    now = datetime.now(UTC)

    # Phase 1: Claim due events in a short lock transaction and commit immediately so
    # slow external I/O (SMTP/HTTP) never holds PostgreSQL row locks open.
    events = list(
        (
            await session.scalars(
                select(OutboxEvent)
                .where(
                    OutboxEvent.status == "pending",
                    OutboxEvent.available_at <= func.now(),
                )
                .order_by(OutboxEvent.created_at.asc())
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    if not events:
        return 0

    claimed_ids: list[UUID] = []
    for ev in events:
        ev.attempts += 1
        if handlers.get(ev.event_type) is None:
            logger.warning(
                "No registered outbox handler for event %s (%s); dead-lettering as failed.",
                ev.id,
                ev.event_type,
            )
            ev.status = "failed"
            ev.processed_at = now
            ev.last_error = f"No handler registered for event_type '{ev.event_type}'."
        else:
            ev.status = "processing"
            claimed_ids.append(ev.id)
    await session.commit()

    if not claimed_ids:
        return 0

    # Phase 2: Execute each claimed event in its own isolated transaction/savepoint
    processed = 0
    for ev_id in claimed_ids:
        await set_tenant_context(session, tenant_id)
        claimed = await session.get(OutboxEvent, ev_id)
        if claimed is None:
            continue
        handler = handlers[claimed.event_type]

        # Snapshot immutable metadata so network-only handlers (e.g., email.send) can run
        # with no open write transaction; DB-writing handlers still run inside a savepoint.
        try:
            async with session.begin_nested():
                await handler(session, claimed)
            claimed.status = "done"
            claimed.processed_at = datetime.now(UTC)
            claimed.last_error = None
            processed += 1
            await session.commit()
        except Exception as exc:
            logger.exception(
                "Outbox handler failed for event %s (%s)", claimed.id, claimed.event_type
            )
            claimed.last_error = f"{type(exc).__name__}: {exc}"[:1000]
            if claimed.attempts >= MAX_ATTEMPTS:
                claimed.status = "failed"
                claimed.processed_at = datetime.now(UTC)
            else:
                backoff_secs = min(300, 2**claimed.attempts)
                claimed.available_at = datetime.now(UTC) + timedelta(seconds=backoff_secs)
                claimed.status = "pending"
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


async def worker_loop(
    handlers: dict[str, EventHandler],
    poll_interval: float = 2.0,
    stop_event: asyncio.Event | None = None,
) -> None:
    """Continuous background loop with graceful drain when ``stop_event`` is set."""
    logger.info("CoreBase outbox worker started (poll=%.1fs)", poll_interval)
    consecutive_errors = 0
    while stop_event is None or not stop_event.is_set():
        try:
            count = await run_worker_once(handlers)
            consecutive_errors = 0
            delay = 0.2 if count > 0 else poll_interval
        except asyncio.CancelledError:
            raise
        except Exception:
            consecutive_errors += 1
            delay = min(30.0, poll_interval * (2 ** min(consecutive_errors, 4)))
            logger.exception("Outbox worker iteration failed; retrying in %.1fs", delay)

        if stop_event is not None:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=delay)
            except TimeoutError:
                continue
        else:
            await asyncio.sleep(delay)
    logger.info("CoreBase outbox worker drained cleanly and exited.")
