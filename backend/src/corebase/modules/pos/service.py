"""POS services: shift lifecycle (open, X/Z-report, close) & receipt queries."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company
from corebase.core.money import parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.pos.models import PosReceipt, PosShift
from corebase.modules.pos.schemas import PosShiftCloseIn, PosShiftOpenIn


async def list_shifts(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[PosShift]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(PosShift.company_id.in_(allowed))
    return list(
        (
            await session.scalars(
                select(PosShift).where(*filters).order_by(PosShift.opened_at.desc())
            )
        ).all()
    )


async def open_shift(session: AsyncSession, actor: Actor, data: PosShiftOpenIn) -> PosShift:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=data.company_id, doc_type="POS-SH"
    )
    shift = PosShift(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        shift_number=num,
        terminal_code=data.terminal_code.upper(),
        ekassa_driver=data.ekassa_driver,
        opened_by=actor.user_id,
        opening_cash=quantize_currency(parse_exact_decimal(data.opening_cash), "AZN"),
        status="open",
    )
    session.add(shift)
    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="pos.shift.opened",
        resource_type="pos_shift",
        resource_id=shift.id,
        payload={"shift_number": num, "driver": shift.ekassa_driver},
    )
    await session.commit()
    return shift


async def close_shift(
    session: AsyncSession, actor: Actor, shift_id: UUID, data: PosShiftCloseIn
) -> PosShift:
    shift = await session.scalar(select(PosShift).where(PosShift.id == shift_id).with_for_update())
    if shift is None:
        raise NotFoundError("POS shift not found.")
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=shift.company_id
    )
    if shift.status != "open":
        raise ConflictError("POS shift is already closed.")
    shift.closing_cash = quantize_currency(parse_exact_decimal(data.closing_cash), "AZN")
    shift.status = "closed"
    shift.closed_at = datetime.now(UTC)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="pos.shift.closed",
        resource_type="pos_shift",
        resource_id=shift.id,
        payload={
            "cash_sales": format(shift.total_cash_sales, "f"),
            "card_sales": format(shift.total_card_sales, "f"),
            "refunds": format(shift.total_refunds, "f"),
        },
    )
    await session.commit()
    return shift


async def list_receipts(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    shift_id: UUID | None = None,
) -> list[PosReceipt]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(PosReceipt.company_id.in_(allowed))
    if shift_id is not None:
        filters.append(PosReceipt.shift_id == shift_id)
    return list(
        (
            await session.scalars(
                select(PosReceipt).where(*filters).order_by(PosReceipt.created_at.desc()).limit(100)
            )
        ).all()
    )
