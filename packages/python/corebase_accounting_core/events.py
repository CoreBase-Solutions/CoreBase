"""Domain events emitted by Accounting Core (ADR-0005, ARCHITECTURE §17, §56)."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import Actor
from corebase_core import enqueue_outbox

EVENT_JOURNAL_ENTRY_CREATED = "accounting.journal-entry.created"
EVENT_JOURNAL_ENTRY_POSTED = "accounting.journal-entry.posted"
EVENT_JOURNAL_ENTRY_REVERSED = "accounting.journal-entry.reversed"
EVENT_PERIOD_LOCKED = "accounting.period.locked"
EVENT_PERIOD_CLOSED = "accounting.period.closed"


async def emit_journal_entry_created(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    entry_id: UUID,
    entry_number: str,
    entry_date: str,
    journal_id: UUID,
) -> UUID:
    return await enqueue_outbox(
        session,
        name=EVENT_JOURNAL_ENTRY_CREATED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload={
            "entry_id": str(entry_id),
            "entry_number": entry_number,
            "entry_date": entry_date,
            "journal_id": str(journal_id),
        },
        version=1,
    )


async def emit_journal_entry_posted(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    entry_id: UUID,
    entry_number: str,
    entry_date: str,
    total_debit: str,
    total_credit: str,
) -> UUID:
    return await enqueue_outbox(
        session,
        name=EVENT_JOURNAL_ENTRY_POSTED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload={
            "entry_id": str(entry_id),
            "entry_number": entry_number,
            "entry_date": entry_date,
            "total_debit": total_debit,
            "total_credit": total_credit,
        },
        version=1,
    )


async def emit_journal_entry_reversed(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    original_entry_id: UUID,
    reversal_entry_id: UUID,
    reason: str,
) -> UUID:
    return await enqueue_outbox(
        session,
        name=EVENT_JOURNAL_ENTRY_REVERSED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload={
            "original_entry_id": str(original_entry_id),
            "reversal_entry_id": str(reversal_entry_id),
            "reason": reason,
        },
        version=1,
    )


async def emit_period_locked(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    period_id: UUID,
    status: str,
) -> UUID:
    return await enqueue_outbox(
        session,
        name=EVENT_PERIOD_LOCKED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload={
            "period_id": str(period_id),
            "status": status,
        },
        version=1,
    )


async def emit_period_closed(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    actor: Actor,
    fiscal_year_id: UUID,
) -> UUID:
    return await enqueue_outbox(
        session,
        name=EVENT_PERIOD_CLOSED,
        tenant_id=tenant_id,
        company_id=company_id,
        actor=actor,
        payload={
            "fiscal_year_id": str(fiscal_year_id),
        },
        version=1,
    )
