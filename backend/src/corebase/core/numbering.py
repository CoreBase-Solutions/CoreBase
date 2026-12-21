"""Company-scoped monotonic document numbering allocator."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company, NumberSeries
from corebase.core.policy import Actor, PolicyService


async def allocate_number(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    company_id: UUID,
    doc_type: str,
    default_prefix: str | None = None,
    default_padding: int = 5,
) -> str:
    """Allocate the next formatted document number under a row lock.

    Safe under concurrent first-use: inserts the default series with
    ``ON CONFLICT DO NOTHING`` and immediately acquires ``FOR UPDATE``.
    Caller owns transaction commit so numbering rolls back if the document fails.
    """
    normalized_type = doc_type.strip().upper()
    prefix = (default_prefix or normalized_type).strip().upper()

    stmt = (
        pg_insert(NumberSeries)
        .values(
            tenant_id=tenant_id,
            company_id=company_id,
            doc_type=normalized_type,
            prefix=prefix,
            next_number=1,
            padding=default_padding,
            is_active=True,
        )
        .on_conflict_do_nothing(index_elements=["tenant_id", "company_id", "doc_type"])
    )
    await session.execute(stmt)

    series = await session.scalar(
        select(NumberSeries)
        .where(
            NumberSeries.tenant_id == tenant_id,
            NumberSeries.company_id == company_id,
            NumberSeries.doc_type == normalized_type,
        )
        .with_for_update()
    )
    if series is None:
        raise NotFoundError(f"Number series not found for {normalized_type}.")
    if not series.is_active:
        raise ConflictError(f"Number series '{normalized_type}' is disabled for this company.")

    current_year = datetime.now(UTC).year
    if series.reset_yearly:
        if series.last_reset_year != current_year:
            series.next_number = 1
            series.last_reset_year = current_year
        seq = series.next_number
        series.next_number = seq + 1
        return f"{series.prefix}-{current_year}-{seq:0{series.padding}d}"

    seq = series.next_number
    series.next_number = seq + 1
    return f"{series.prefix}-{seq:0{series.padding}d}"


async def list_number_series(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
) -> list[NumberSeries]:
    await PolicyService.require(session, actor, "core.company.read", company_id=company_id)
    stmt = select(NumberSeries)
    if company_id is not None:
        stmt = stmt.where(NumberSeries.company_id == company_id)
    return list((await session.scalars(stmt.order_by(NumberSeries.doc_type.asc()))).all())


async def upsert_number_series(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    doc_type: str,
    prefix: str,
    padding: int,
    is_active: bool,
    reset_yearly: bool = False,
) -> NumberSeries:
    await PolicyService.require(session, actor, "core.company.write", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    normalized_type = doc_type.strip().upper()
    normalized_prefix = prefix.strip().upper()

    series = await session.scalar(
        select(NumberSeries)
        .where(
            NumberSeries.company_id == company_id,
            NumberSeries.doc_type == normalized_type,
        )
        .with_for_update()
    )
    if series is None:
        series = NumberSeries(
            tenant_id=actor.tenant_id,
            company_id=company_id,
            doc_type=normalized_type,
            prefix=normalized_prefix,
            padding=padding,
            is_active=is_active,
            reset_yearly=reset_yearly,
        )
        session.add(series)
        await session.flush()
    else:
        series.prefix = normalized_prefix
        series.padding = padding
        series.is_active = is_active
        series.reset_yearly = reset_yearly

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.number_series.saved",
        resource_type="number_series",
        resource_id=series.id,
        payload={
            "company_id": str(company_id),
            "doc_type": normalized_type,
            "prefix": normalized_prefix,
            "is_active": is_active,
        },
    )
    await session.commit()
    return series
