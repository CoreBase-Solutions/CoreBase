r"""Helpdesk outbox event helpers wrapping corebase_core.events.enqueue_outbox.

All events strictly conform to canonical naming regex ^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*){2,}$
and payload schemas specified in Specification V9 §20.

Confidentiality invariant (§16.2):
Internal notes (message_type == 'internal-note') MUST NEVER emit an outbox event.
Message bodies are never emitted in outbox payloads.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import Actor
from corebase_core import enqueue_outbox

EVENT_TICKET_CREATED = "helpdesk.ticket.created"
EVENT_TICKET_ASSIGNED = "helpdesk.ticket.assigned"
EVENT_TICKET_STATUS_CHANGED = "helpdesk.ticket.status-changed"
EVENT_TICKET_REOPENED = "helpdesk.ticket.reopened"
EVENT_TICKET_MESSAGE_POSTED = "helpdesk.ticket.message-posted"


async def emit_ticket_created(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    ticket_id: UUID,
    ticket_number: str,
    customer_party_id: UUID,
) -> UUID:
    """Emit helpdesk.ticket.created outbox event."""
    payload = {
        "ticket_id": str(ticket_id),
        "company_id": str(company_id),
        "ticket_number": ticket_number,
        "status": "open",
        "customer_party_id": str(customer_party_id),
    }
    return await enqueue_outbox(
        session,
        name=EVENT_TICKET_CREATED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload=payload,
    )


async def emit_ticket_assigned(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    ticket_id: UUID,
    assigned_team_id: UUID | None,
    assigned_user_id: UUID | None,
) -> UUID:
    """Emit helpdesk.ticket.assigned outbox event."""
    payload = {
        "ticket_id": str(ticket_id),
        "assigned_team_id": str(assigned_team_id) if assigned_team_id else None,
        "assigned_user_id": str(assigned_user_id) if assigned_user_id else None,
    }
    return await enqueue_outbox(
        session,
        name=EVENT_TICKET_ASSIGNED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload=payload,
    )


async def emit_ticket_status_changed(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    ticket_id: UUID,
    from_status: str,
    to_status: str,
    cycle_number: int,
) -> UUID:
    """Emit helpdesk.ticket.status-changed outbox event."""
    payload = {
        "ticket_id": str(ticket_id),
        "from_status": from_status,
        "to_status": to_status,
        "cycle_number": cycle_number,
    }
    return await enqueue_outbox(
        session,
        name=EVENT_TICKET_STATUS_CHANGED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload=payload,
    )


async def emit_ticket_reopened(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    ticket_id: UUID,
    reopened_by_user_id: UUID,
    new_cycle_number: int,
    reason: str,
) -> UUID:
    """Emit helpdesk.ticket.reopened outbox event."""
    payload = {
        "ticket_id": str(ticket_id),
        "reopened_by_user_id": str(reopened_by_user_id),
        "new_cycle_number": new_cycle_number,
        "reason": reason,
    }
    return await enqueue_outbox(
        session,
        name=EVENT_TICKET_REOPENED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload=payload,
    )


async def emit_ticket_message_posted(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    ticket_id: UUID,
    message_id: UUID,
    message_type: str,
    recorded_by_user_id: UUID,
    sender_party_id: UUID | None,
) -> UUID | None:
    """Emit helpdesk.ticket.message-posted outbox event.

    CRITICAL (§16.2): internal-note produces NO outbox event.
    """
    if message_type == "internal-note":
        return None

    payload = {
        "ticket_id": str(ticket_id),
        "message_id": str(message_id),
        "message_type": message_type,
        "recorded_by_user_id": str(recorded_by_user_id),
        "sender_party_id": str(sender_party_id) if sender_party_id else None,
    }
    return await enqueue_outbox(
        session,
        name=EVENT_TICKET_MESSAGE_POSTED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload=payload,
    )


__all__ = [
    "EVENT_TICKET_ASSIGNED",
    "EVENT_TICKET_CREATED",
    "EVENT_TICKET_MESSAGE_POSTED",
    "EVENT_TICKET_REOPENED",
    "EVENT_TICKET_STATUS_CHANGED",
    "emit_ticket_assigned",
    "emit_ticket_created",
    "emit_ticket_message_posted",
    "emit_ticket_reopened",
    "emit_ticket_status_changed",
]
