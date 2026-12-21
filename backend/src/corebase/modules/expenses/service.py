"""Expense Advances & Business Trip Per-Diem services (Account 244 workflow)."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company
from corebase.core.money import parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.expenses.models import ExpenseAdvance, ExpenseItem
from corebase.modules.expenses.schemas import ExpenseAdvanceCreate, ExpenseItemCreate

MAX_PAGE_LIMIT = 100
_AZ_PER_DIEM_BAKU = Decimal("125.00")
_AZ_PER_DIEM_REGIONS = Decimal("95.00")


def _default_per_diem(destination: str | None, is_foreign: bool) -> Decimal:
    if is_foreign:
        return Decimal("150.00")
    dest = (destination or "").strip().lower()
    if any(k in dest for k in ("baku", "bakı", "baki")):  # noqa: RUF001
        return _AZ_PER_DIEM_BAKU
    return _AZ_PER_DIEM_REGIONS


async def _load_items(session: AsyncSession, advance_id: UUID) -> list[ExpenseItem]:
    return list(
        (
            await session.scalars(
                select(ExpenseItem)
                .where(ExpenseItem.advance_id == advance_id)
                .order_by(ExpenseItem.expense_date.asc(), ExpenseItem.id.asc())
            )
        ).all()
    )


async def list_advances(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[ExpenseAdvance, list[ExpenseItem]]], int]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(ExpenseAdvance.company_id.in_(allowed))
    if status:
        filters.append(ExpenseAdvance.status == status)

    total = int((await session.scalar(select(func.count(ExpenseAdvance.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(ExpenseAdvance)
                .where(*filters)
                .order_by(ExpenseAdvance.issue_date.desc(), ExpenseAdvance.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    if not rows:
        return [], total
    ids = [r.id for r in rows]
    all_items = (
        await session.scalars(
            select(ExpenseItem)
            .where(ExpenseItem.advance_id.in_(ids))
            .order_by(ExpenseItem.expense_date.asc(), ExpenseItem.id.asc())
        )
    ).all()
    by_adv: dict[UUID, list[ExpenseItem]] = {i: [] for i in ids}
    for it in all_items:
        by_adv[it.advance_id].append(it)
    return [(r, by_adv[r.id]) for r in rows], total


async def create_advance(
    session: AsyncSession, actor: Actor, data: ExpenseAdvanceCreate
) -> tuple[ExpenseAdvance, list[ExpenseItem]]:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")

    ref = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=data.company_id, doc_type="EXP"
    )
    adv_amt = quantize_currency(parse_exact_decimal(data.advance_amount), data.currency)

    per_diem = Decimal("0")
    if data.advance_type == "business_trip":
        per_diem = (
            quantize_currency(parse_exact_decimal(data.per_diem_rate), data.currency)
            if data.per_diem_rate is not None
            else quantize_currency(
                _default_per_diem(data.destination, data.is_foreign), data.currency
            )
        )

    adv = ExpenseAdvance(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        reference=ref,
        employee_name=data.employee_name,
        employee_party_id=data.employee_party_id,
        advance_type=data.advance_type,
        destination=data.destination,
        is_foreign=data.is_foreign,
        trip_days=data.trip_days,
        per_diem_rate=per_diem,
        advance_amount=adv_amt,
        spent_amount=Decimal("0"),
        balance_due=quantize_currency(Decimal("0") - adv_amt, data.currency),
        currency=data.currency,
        status="draft",
        issue_date=data.issue_date,
        notes=data.notes,
        created_by=actor.user_id,
    )
    session.add(adv)
    await session.flush()

    items: list[ExpenseItem] = []
    if data.advance_type == "business_trip" and data.trip_days > 0 and per_diem > 0:
        pd_total = quantize_currency(per_diem * Decimal(data.trip_days), data.currency)
        pd_item = ExpenseItem(
            tenant_id=actor.tenant_id,
            advance_id=adv.id,
            expense_date=data.issue_date,
            category="per_diem",
            description=f"Per-diem ({data.trip_days}d x {per_diem:.2f} {data.currency})",
            amount=pd_total,
            tax_deductible=True,
        )
        session.add(pd_item)
        items.append(pd_item)
        adv.spent_amount = pd_total
        adv.balance_due = quantize_currency(adv.spent_amount - adv.advance_amount, adv.currency)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="expenses.advance.created",
        resource_type="expense_advance",
        resource_id=adv.id,
        payload={"reference": ref, "type": adv.advance_type, "advance_amount": str(adv_amt)},
    )
    await session.commit()
    return adv, items


async def add_item(
    session: AsyncSession, actor: Actor, advance_id: UUID, data: ExpenseItemCreate
) -> tuple[ExpenseAdvance, list[ExpenseItem]]:
    adv = await session.scalar(
        select(ExpenseAdvance).where(ExpenseAdvance.id == advance_id).with_for_update()
    )
    if adv is None:
        raise NotFoundError("Expense advance not found.")
    await PolicyService.require(session, actor, "accounting.entry.draft", company_id=adv.company_id)
    if adv.status != "draft":
        raise ConflictError("Items can only be added to draft expense reports.")

    amt = quantize_currency(parse_exact_decimal(data.amount), adv.currency)
    item = ExpenseItem(
        tenant_id=actor.tenant_id,
        advance_id=adv.id,
        expense_date=data.expense_date,
        category=data.category,
        description=data.description,
        receipt_ref=data.receipt_ref,
        eqaime_number=data.eqaime_number,
        amount=amt,
        tax_deductible=data.tax_deductible,
    )
    session.add(item)
    adv.spent_amount = quantize_currency(adv.spent_amount + amt, adv.currency)
    adv.balance_due = quantize_currency(adv.spent_amount - adv.advance_amount, adv.currency)
    adv.version += 1
    await session.flush()
    items = await _load_items(session, adv.id)
    await session.commit()
    return adv, items


async def transition_advance(
    session: AsyncSession, actor: Actor, advance_id: UUID, target_status: str
) -> tuple[ExpenseAdvance, list[ExpenseItem]]:
    adv = await session.scalar(
        select(ExpenseAdvance).where(ExpenseAdvance.id == advance_id).with_for_update()
    )
    if adv is None:
        raise NotFoundError("Expense advance not found.")

    perm = (
        "accounting.entry.post"
        if target_status in ("approved", "settled")
        else "accounting.entry.draft"
    )
    await PolicyService.require(session, actor, perm, company_id=adv.company_id)

    valid_transitions = {
        "submitted": {"draft"},
        "approved": {"submitted"},
        "rejected": {"submitted"},
        "settled": {"approved"},
    }
    allowed_from = valid_transitions.get(target_status, set())
    if adv.status not in allowed_from:
        raise ConflictError(
            f"Cannot transition expense report from '{adv.status}' to '{target_status}'."
        )

    adv.status = target_status
    if target_status == "approved":
        adv.approved_by = actor.user_id
    adv.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action=f"expenses.advance.{target_status}",
        resource_type="expense_advance",
        resource_id=adv.id,
        payload={"spent": str(adv.spent_amount), "balance_due": str(adv.balance_due)},
    )
    await session.flush()
    items = await _load_items(session, adv.id)
    await session.commit()
    return adv, items
