"""Sales domain events — ADR-0005 §17, §30 Sales row.

Every Sales mutation that §30/§55 treats as a business event is written to
the ONE transactional outbox (``corebase_core.enqueue_outbox``) inside the
SAME transaction as the domain change. Event names follow the namespaced
``module.aggregate.event`` convention and are declared in the Sales manifest
(``SALES_EVENTS``) — the manifest is the machine-checkable declaration of
what this module emits.
"""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import Actor

#: The Sales event vocabulary — single source of truth is the manifest
#: declaration (machine-checked by the unit suite); re-exported here as the
#: emitter's vocabulary.
from .manifest import SALES_EVENTS


async def emit_sales_event(
    session: AsyncSession,
    *,
    name: str,
    tenant_id: UUID,
    actor: Actor,
    payload: dict[str, Any],
    company_id: UUID | None = None,
    correlation_id: UUID | None = None,
) -> UUID:
    """Write one Sales event to the transactional outbox (ADR-0005).

    The caller's transaction commits the event atomically with the domain
    change; the platform dispatcher delivers at-least-once. An unknown event
    name is a programming error and raises immediately.
    """
    if name not in SALES_EVENTS:
        raise ValueError(f"unknown Sales event: {name}")
    from corebase_core import enqueue_outbox

    return await enqueue_outbox(
        session,
        name=name,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload=payload,
        correlation_id=correlation_id,
    )


__all__ = ["SALES_EVENTS", "emit_sales_event"]
