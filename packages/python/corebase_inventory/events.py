"""Inventory domain events — ADR-0005 §17, §30 Inventory row.

Every Inventory mutation that §30 treats as a business event is written to
the ONE transactional outbox inside the SAME transaction as the domain
change. Event names follow the namespaced ``module.aggregate.event``
convention and are declared in the manifest (``INVENTORY_EVENTS``) — the
manifest is the machine-checkable declaration of what this module emits.

``inventory.stock.low`` is a FACT event: its payload describes a COMMITTED
ledger condition (balance at/below the tenant's declared reorder point),
evaluated exactly once per level crossing — never an intent or a request.
"""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import Actor

from .manifest import INVENTORY_EVENTS


async def emit_inventory_event(
    session: AsyncSession,
    *,
    name: str,
    tenant_id: UUID,
    actor: Actor,
    payload: dict[str, Any],
    company_id: UUID | None = None,
    correlation_id: UUID | None = None,
) -> UUID:
    """Write one Inventory event to the transactional outbox (ADR-0005)."""
    if name not in INVENTORY_EVENTS:
        raise ValueError(f"unknown Inventory event: {name}")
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


__all__ = ["INVENTORY_EVENTS", "emit_inventory_event"]
