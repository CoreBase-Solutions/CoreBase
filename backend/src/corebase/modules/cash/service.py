"""Cashbook services: registers, KMO/KMI vouchers, and monthly cashless-law limit checks."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.cash.models import CashRegister, CashVoucher
from corebase.modules.cash.schemas import CashRegisterCreate, CashVoucherCreate

ZERO = Decimal("0").quantize(MONEY_SCALE)


async def list_registers(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[CashRegister]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    stmt = select(CashRegister).where(CashRegister.is_active.is_(True))
    if allowed is not None:
        stmt = stmt.where(CashRegister.company_id.in_(allowed))
    return list((await session.scalars(stmt.order_by(CashRegister.code.asc()))).all())


async def create_register(
    session: AsyncSession, actor: Actor, data: CashRegisterCreate
) -> CashRegister:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    reg = CashRegister(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        name=data.name,
        currency=data.currency,
        gl_account_id=data.gl_account_id,
        monthly_cash_limit=quantize_currency(
            parse_exact_decimal(data.monthly_cash_limit), data.currency
        ),
    )
    session.add(reg)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Cash register code '{reg.code}' already exists.") from exc
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="cash.register.created",
        resource_type="cash_register",
        resource_id=reg.id,
        payload={"code": reg.code, "currency": reg.currency},
    )
    await session.commit()
    return reg


async def list_vouchers(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    register_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[CashVoucher], int]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(CashVoucher.company_id.in_(allowed))
    if register_id is not None:
        filters.append(CashVoucher.register_id == register_id)
    total = int((await session.scalar(select(func.count(CashVoucher.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(CashVoucher)
                .where(*filters)
                .order_by(CashVoucher.voucher_date.desc(), CashVoucher.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_voucher(
    session: AsyncSession, actor: Actor, data: CashVoucherCreate
) -> tuple[CashVoucher, Decimal, bool]:
    """Record a Cash-In (KMO) or Cash-Out (KMI) voucher and check monthly cash-out limit."""
    reg = await session.scalar(
        select(CashRegister).where(CashRegister.id == data.register_id).with_for_update()
    )
    if reg is None or not reg.is_active:
        raise NotFoundError("Active cash register not found.")
    await PolicyService.require(session, actor, "accounting.entry.draft", company_id=reg.company_id)

    amt = quantize_currency(parse_exact_decimal(data.amount), reg.currency)
    if data.voucher_type == "in":
        new_bal = quantize_currency(reg.balance + amt, reg.currency)
        doc_type = "KMO"
    else:
        if reg.balance < amt:
            raise ConflictError(
                f"Insufficient cash register balance ({format(reg.balance, 'f')} {reg.currency})."
            )
        new_bal = quantize_currency(reg.balance - amt, reg.currency)
        doc_type = "KMI"

    vnum = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=reg.company_id, doc_type=doc_type
    )
    reg.balance = new_bal

    voucher = CashVoucher(
        tenant_id=actor.tenant_id,
        company_id=reg.company_id,
        register_id=reg.id,
        voucher_type=data.voucher_type,
        voucher_number=vnum,
        voucher_date=data.voucher_date,
        party_id=data.party_id,
        counterparty_name=data.counterparty_name,
        person_id_doc=data.person_id_doc,
        basis=data.basis,
        amount=amt,
        currency=reg.currency,
        balance_after=new_bal,
        created_by=actor.user_id,
    )
    session.add(voucher)
    await session.flush()

    # Check monthly cash outflow total against Azerbaijan Cashless Settlements Law limit
    month_start = date(data.voucher_date.year, data.voucher_date.month, 1)
    if data.voucher_date.month == 12:
        next_month = date(data.voucher_date.year + 1, 1, 1)
    else:
        next_month = date(data.voucher_date.year, data.voucher_date.month + 1, 1)

    monthly_out_raw = await session.scalar(
        select(func.coalesce(func.sum(CashVoucher.amount), 0)).where(
            CashVoucher.company_id == reg.company_id,
            CashVoucher.voucher_type == "out",
            CashVoucher.currency == reg.currency,
            CashVoucher.voucher_date >= month_start,
            CashVoucher.voucher_date < next_month,
        )
    )
    monthly_out = quantize_currency(Decimal(str(monthly_out_raw or 0)), reg.currency)
    limit_warning = reg.monthly_cash_limit > ZERO and monthly_out > reg.monthly_cash_limit

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action=f"cash.voucher.{data.voucher_type}",
        resource_type="cash_voucher",
        resource_id=voucher.id,
        payload={
            "voucher_number": vnum,
            "amount": format(amt, "f"),
            "cash_limit_warning": limit_warning,
        },
    )
    await session.commit()
    return voucher, monthly_out, limit_warning
