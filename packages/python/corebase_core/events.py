"""Event bus + transactional outbox — ADR-0005, ARCHITECTURE.md §17, §56.

Transactional outbox: a domain change and its outbox record commit atomically
(same transaction). The dispatcher polls the outbox and delivers at-least-once;
consumers MUST be idempotent on ``envelope.id`` (INV-19).

Worker context (§56, corrected): workers NEVER hold ambient tenant state and
NEVER use the privileged migrator path for delivery. The dispatcher enumerates
tenant ids from the platform registry (runtime-readable by design — migration
0002) and opens a dedicated RLS-scoped session per tenant for scanning and
marking. A tenant's rows are only ever touched inside that tenant's own
context; the global (context-less) view remains fail-closed empty.
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .contracts_shim import Actor, make_envelope
from .db import get_session_factory, tenant_session
from .settings import Settings

logger = logging.getLogger(__name__)

Handler = Callable[[Any], Awaitable[None]]


class EventBus:
    """In-process typed-event bus (§17). Handlers subscribe per event name."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: Handler) -> None:
        self._handlers[event_name].append(handler)

    async def publish(self, envelope: Any) -> int:
        """Dispatch one envelope to subscribers; at-least-once to in-proc handlers."""
        delivered = 0
        for handler in self._handlers.get(envelope.name, []):
            await handler(envelope)
            delivered += 1
        return delivered


async def enqueue_outbox(
    session: AsyncSession,
    *,
    name: str,
    tenant_id: UUID,
    company_id: UUID | None,
    actor: Actor,
    payload: dict[str, Any],
    version: int = 1,
    correlation_id: UUID | None = None,
) -> UUID:
    """Insert an outbox row in the CALLER's transaction (atomic with the
    domain change, §56). Returns the envelope id."""
    envelope = make_envelope(
        name=name,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload=payload,
        version=version,
        correlation_id=correlation_id,
    )
    await session.execute(
        text(
            "INSERT INTO event_outbox (id, tenant_id, name, version, payload,"
            " occurred_at, actor_json, correlation_id, published_at)"
            " VALUES (:id, :tenant_id, :name, :version, CAST(:payload AS jsonb),"
            " :occurred_at, CAST(:actor AS jsonb), :correlation_id, NULL)"
        ),
        {
            "id": str(envelope.id),
            "tenant_id": str(envelope.tenant_id),
            "name": envelope.name,
            "version": envelope.version,
            "payload": _dump(envelope.payload),
            "occurred_at": envelope.occurred_at,
            "actor": _dump(envelope.actor.model_dump(mode="json")),
            "correlation_id": str(envelope.correlation_id),
        },
    )
    return envelope.id


async def _scan_tenants(settings: Settings) -> list[UUID]:
    """Enumerate tenant ids via the registry (runtime-readable, migration 0002).

    This is infrastructure discovery, not tenant-data access: only the id
    column of the registry is read, outside any tenant context.
    """
    factory = get_session_factory(settings)
    async with factory() as session:
        rows = (
            await session.execute(
                text("SELECT id FROM tenants WHERE disabled_at IS NULL ORDER BY id ASC")
            )
        ).all()
    return [UUID(str(r[0])) for r in rows]


class OutboxDispatcher:
    """Polls ``event_outbox`` per tenant and delivers to the bus (at-least-once).

    Delivery marks ``published_at``; failed deliveries stay pending (retry on
    next tick). Consumers are responsible for idempotency on envelope id.
    Every scan/mark runs inside the tenant's own RLS-scoped session (§56):
    worker context is re-derived from the tenant registry, never ambient.
    """

    def __init__(self, bus: EventBus, settings: Settings) -> None:
        self._bus = bus
        self._settings = settings
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def poll_once(self) -> int:
        """One dispatch pass over pending outbox rows, tenant by tenant."""
        delivered = 0
        for tenant_id in await _scan_tenants(self._settings):
            delivered += await self._poll_tenant(tenant_id)
        return delivered

    async def _poll_tenant(self, tenant_id: UUID) -> int:
        delivered = 0
        async with tenant_session(self._settings, tenant_id) as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT id, name, version, payload, occurred_at,"
                        " actor_json, correlation_id FROM event_outbox"
                        " WHERE published_at IS NULL AND tenant_id = :tid"
                        " ORDER BY occurred_at ASC, id ASC LIMIT 100"
                        " FOR UPDATE SKIP LOCKED"
                    ),
                    {"tid": str(tenant_id)},
                )
            ).all()
            for row in rows:
                (
                    id_,
                    name,
                    version,
                    payload,
                    _occurred_at,
                    actor_json,
                    correlation_id,
                ) = row
                envelope = make_envelope(
                    name=name,
                    tenant_id=tenant_id,
                    actor=Actor(
                        **(actor_json if isinstance(actor_json, dict) else _load(actor_json))
                    ),
                    payload=payload if isinstance(payload, dict) else _load(payload),
                    version=int(version),
                    correlation_id=UUID(str(correlation_id)),
                )
                try:
                    await self._bus.publish(envelope)
                except Exception:
                    logger.exception("outbox delivery failed for %s", id_)
                    continue
                await session.execute(
                    text(
                        "UPDATE event_outbox SET published_at = NOW()"
                        " WHERE id = :id AND published_at IS NULL"
                    ),
                    {"id": str(id_)},
                )
                delivered += 1
        return delivered

    async def run_forever(self, poll_seconds: float = 0.5) -> None:
        """Worker loop (§56: worker context is derived per tenant each pass)."""
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=poll_seconds)
            except TimeoutError:
                await self.poll_once()


def _dump(data: Any) -> str:
    import json

    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def _load(raw: Any) -> Any:
    import json

    return json.loads(raw) if isinstance(raw, str) else raw


__all__ = ["EventBus", "OutboxDispatcher", "enqueue_outbox"]
