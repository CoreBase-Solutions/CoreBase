"""Accounting Core services: CoA, Fiscal Periods, Journals, Double-Entry Posting & Reports."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from corebase.core.models import Company, Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.accounting.closing_service import resolve_fx_rate
from corebase.modules.accounting.models import (
    Account,
    CostCenter,
    FiscalPeriod,
    Journal,
    JournalEntry,
    JournalLine,
)
from corebase.modules.accounting.schemas import (
    AccountActivityRow,
    AccountCreate,
    BalanceSheetOut,
    CostCenterCreate,
    FinancialStatementsOut,
    FiscalPeriodCreate,
    IncomeStatementOut,
    JournalCreate,
    JournalEntryCreate,
    JournalEntryUpdate,
    JournalLineInput,
    StatementLineOut,
    TrialBalanceOut,
    TrialBalanceRow,
)

MAX_PAGE_LIMIT = 100
ZERO = Decimal("0").quantize(MONEY_SCALE)
ONE = Decimal("1").quantize(MONEY_SCALE)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_accounts(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[Account]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "accounting.setup.read", company_id=company_id
    )
    stmt = select(Account)
    if allowed_companies is not None:
        stmt = stmt.where(Account.company_id.in_(allowed_companies))
    return list((await session.scalars(stmt.order_by(Account.code.asc()))).all())


async def create_account(session: AsyncSession, actor: Actor, data: AccountCreate) -> Account:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")

    acct = Account(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        name=data.name,
        account_type=data.account_type,
        currency=data.currency,
    )
    session.add(acct)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Account code '{acct.code}' already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.account.created",
        resource_type="account",
        resource_id=acct.id,
        payload={"code": acct.code, "type": acct.account_type},
    )
    await session.commit()
    return acct


async def list_periods(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[FiscalPeriod]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "accounting.setup.read", company_id=company_id
    )
    stmt = select(FiscalPeriod)
    if allowed_companies is not None:
        stmt = stmt.where(FiscalPeriod.company_id.in_(allowed_companies))
    return list((await session.scalars(stmt.order_by(FiscalPeriod.start_date.desc()))).all())


async def create_period(
    session: AsyncSession, actor: Actor, data: FiscalPeriodCreate
) -> FiscalPeriod:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if data.end_date < data.start_date:
        raise ValidationError("Period end_date must be on or after start_date.")
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")

    overlap = await session.scalar(
        select(FiscalPeriod.code).where(
            FiscalPeriod.company_id == data.company_id,
            FiscalPeriod.start_date <= data.end_date,
            FiscalPeriod.end_date >= data.start_date,
        )
    )
    if overlap is not None:
        raise ConflictError(f"Fiscal period dates overlap with existing period '{overlap}'.")

    period = FiscalPeriod(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        start_date=data.start_date,
        end_date=data.end_date,
        status="open",
    )
    session.add(period)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Fiscal period '{period.code}' already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.period.created",
        resource_type="fiscal_period",
        resource_id=period.id,
        payload={"code": period.code},
    )
    await session.commit()
    return period


async def close_period(session: AsyncSession, actor: Actor, period_id: UUID) -> FiscalPeriod:
    company_id = await session.scalar(
        select(FiscalPeriod.company_id).where(FiscalPeriod.id == period_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "accounting.setup.write")
        raise NotFoundError("Fiscal period not found.")
    await PolicyService.require(session, actor, "accounting.setup.write", company_id=company_id)
    period = await session.scalar(
        select(FiscalPeriod).where(FiscalPeriod.id == period_id).with_for_update()
    )
    if period is None:
        raise NotFoundError("Fiscal period not found.")
    if period.status == "closed":
        return period
    open_drafts = int(
        (
            await session.scalar(
                select(func.count(JournalEntry.id)).where(
                    JournalEntry.company_id == period.company_id,
                    JournalEntry.status == "draft",
                    JournalEntry.entry_date >= period.start_date,
                    JournalEntry.entry_date <= period.end_date,
                )
            )
        )
        or 0
    )
    if open_drafts > 0:
        raise ConflictError(
            f"Cannot close period '{period.code}' while {open_drafts} draft journal entry(ies) "
            "remain open in this date range."
        )
    period.status = "closed"
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.period.closed",
        resource_type="fiscal_period",
        resource_id=period.id,
        payload={"code": period.code},
    )
    await session.commit()
    return period


async def list_journals(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[Journal]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "accounting.setup.read", company_id=company_id
    )
    stmt = select(Journal)
    if allowed_companies is not None:
        stmt = stmt.where(Journal.company_id.in_(allowed_companies))
    return list((await session.scalars(stmt.order_by(Journal.code.asc()))).all())


async def create_journal(session: AsyncSession, actor: Actor, data: JournalCreate) -> Journal:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")

    journal = Journal(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        name=data.name,
        journal_type=data.journal_type,
    )
    session.add(journal)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Journal code '{journal.code}' already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.journal.created",
        resource_type="journal",
        resource_id=journal.id,
        payload={"code": journal.code, "type": journal.journal_type},
    )
    await session.commit()
    return journal


async def list_cost_centers(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[CostCenter]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "accounting.setup.read", company_id=company_id
    )
    stmt = select(CostCenter).where(CostCenter.is_active.is_(True))
    if allowed_companies is not None:
        stmt = stmt.where(CostCenter.company_id.in_(allowed_companies))
    return list((await session.scalars(stmt.order_by(CostCenter.code.asc()))).all())


async def create_cost_center(
    session: AsyncSession, actor: Actor, data: CostCenterCreate
) -> CostCenter:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    cc = CostCenter(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        name=data.name,
    )
    session.add(cc)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Cost center code '{cc.code}' already exists.") from exc
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.cost_center.created",
        resource_type="cost_center",
        resource_id=cc.id,
        payload={"code": cc.code, "name": cc.name},
    )
    await session.commit()
    return cc


async def _load_entry_lines(session: AsyncSession, entry_id: UUID) -> list[JournalLine]:
    return list(
        (
            await session.scalars(
                select(JournalLine)
                .where(JournalLine.entry_id == entry_id)
                .order_by(JournalLine.line_no.asc())
            )
        ).all()
    )


async def _require_open_period(session: AsyncSession, company_id: UUID, target_date: date) -> None:
    period = await session.scalar(
        select(FiscalPeriod).where(
            FiscalPeriod.company_id == company_id,
            FiscalPeriod.start_date <= target_date,
            FiscalPeriod.end_date >= target_date,
            FiscalPeriod.status == "open",
        )
    )
    if period is None:
        raise ConflictError(
            f"No open fiscal period covers accounting date {target_date.isoformat()}."
        )


async def list_entries(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    journal_id: UUID | None = None,
    status: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[JournalEntry, list[JournalLine]]], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(JournalEntry.company_id.in_(allowed_companies))
    if journal_id is not None:
        filters.append(JournalEntry.journal_id == journal_id)
    if status:
        filters.append(JournalEntry.status == status)
    if search and search.strip():
        pat = f"%{_escape_like(search.strip())}%"
        filters.append(
            or_(
                JournalEntry.reference.ilike(pat, escape="\\"),
                JournalEntry.memo.ilike(pat, escape="\\"),
                JournalEntry.entry_number.ilike(pat, escape="\\"),
            )
        )

    total = int((await session.scalar(select(func.count(JournalEntry.id)).where(*filters))) or 0)
    entries = list(
        (
            await session.scalars(
                select(JournalEntry)
                .where(*filters)
                .order_by(JournalEntry.entry_date.desc(), JournalEntry.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    if not entries:
        return [], total
    entry_ids = [e.id for e in entries]
    all_lines = (
        await session.scalars(
            select(JournalLine)
            .where(JournalLine.entry_id.in_(entry_ids))
            .order_by(JournalLine.entry_id.asc(), JournalLine.line_no.asc())
        )
    ).all()
    lines_by_entry: dict[UUID, list[JournalLine]] = {eid: [] for eid in entry_ids}
    for ln in all_lines:
        lines_by_entry[ln.entry_id].append(ln)
    return [(e, lines_by_entry[e.id]) for e in entries], total


async def _prepare_entry_lines(
    session: AsyncSession,
    *,
    company: Company,
    entry_date: date,
    currency: str,
    raw_fx_rate: str | None,
    raw_lines: list[JournalLineInput],
) -> tuple[
    Decimal,
    Decimal,
    Decimal,
    Decimal,
    Decimal,
    list[tuple[UUID, UUID | None, UUID | None, str, Decimal, Decimal, Decimal, Decimal]],
]:
    """Validate accounts/analytics and compute balanced transaction + base-currency lines."""
    account_ids = {ln.account_id for ln in raw_lines}
    accounts = {
        a.id: a
        for a in (
            await session.scalars(
                select(Account).where(
                    Account.id.in_(account_ids),
                    Account.company_id == company.id,
                    Account.is_active.is_(True),
                )
            )
        ).all()
    }
    if len(accounts) != len(account_ids):
        raise ValidationError("Every journal line must reference an active account in the company.")

    party_ids = {ln.party_id for ln in raw_lines if ln.party_id is not None}
    if party_ids:
        found_parties = set(
            (await session.scalars(select(Party.id).where(Party.id.in_(party_ids)))).all()
        )
        if len(found_parties) != len(party_ids):
            raise ValidationError("One or more referenced parties do not exist.")

    cc_ids = {ln.cost_center_id for ln in raw_lines if ln.cost_center_id is not None}
    if cc_ids:
        found_ccs = set(
            (
                await session.scalars(
                    select(CostCenter.id).where(
                        CostCenter.id.in_(cc_ids), CostCenter.company_id == company.id
                    )
                )
            ).all()
        )
        if len(found_ccs) != len(cc_ids):
            raise ValidationError("One or more referenced cost centers do not exist in company.")

    if raw_fx_rate is not None:
        fx_rate = parse_exact_decimal(raw_fx_rate).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    elif currency == company.currency:
        fx_rate = ONE
    else:
        resolved = await resolve_fx_rate(
            session, currency=currency, base_currency=company.currency, on_date=entry_date
        )
        if resolved is None:
            raise ValidationError(
                f"No FX rate available for {currency}/{company.currency} on "
                f"{entry_date.isoformat()}; supply fx_rate explicitly or sync CBAR rates."
            )
        fx_rate = resolved

    total_debit = ZERO
    total_credit = ZERO
    total_base_debit = ZERO
    total_base_credit = ZERO
    parsed: list[
        tuple[UUID, UUID | None, UUID | None, str, Decimal, Decimal, Decimal, Decimal]
    ] = []
    last_dr_idx = -1
    last_cr_idx = -1

    for idx, ln in enumerate(raw_lines):
        dr = quantize_currency(parse_exact_decimal(ln.debit), currency)
        cr = quantize_currency(parse_exact_decimal(ln.credit), currency)
        if not ((dr > 0 and cr == 0) or (cr > 0 and dr == 0)):
            raise ValidationError("Each journal line must have either a positive debit or credit.")
        b_dr = quantize_currency(dr * fx_rate, company.currency) if dr > 0 else ZERO
        b_cr = quantize_currency(cr * fx_rate, company.currency) if cr > 0 else ZERO
        if dr > 0:
            last_dr_idx = idx
        if cr > 0:
            last_cr_idx = idx
        total_debit = quantize_currency(total_debit + dr, currency)
        total_credit = quantize_currency(total_credit + cr, currency)
        total_base_debit = quantize_currency(total_base_debit + b_dr, company.currency)
        total_base_credit = quantize_currency(total_base_credit + b_cr, company.currency)
        parsed.append(
            (ln.account_id, ln.party_id, ln.cost_center_id, ln.description, dr, cr, b_dr, b_cr)
        )

    if total_debit <= 0 or total_debit != total_credit:
        raise ValidationError(
            f"Unbalanced journal entry: debits ({format(total_debit, 'f')}) != "
            f"credits ({format(total_credit, 'f')})."
        )

    # Reconcile any sub-minor-unit FX rounding residual so base debits == base credits exactly
    base_diff = quantize_currency(total_base_debit - total_base_credit, company.currency)
    if base_diff != ZERO:
        if base_diff > ZERO and last_cr_idx >= 0:
            a, p, cc, d, dr, cr, b_dr, b_cr = parsed[last_cr_idx]
            parsed[last_cr_idx] = (
                a,
                p,
                cc,
                d,
                dr,
                cr,
                b_dr,
                quantize_currency(b_cr + base_diff, company.currency),
            )
            total_base_credit = quantize_currency(total_base_credit + base_diff, company.currency)
        elif base_diff < ZERO and last_dr_idx >= 0:
            adj = abs(base_diff).quantize(MONEY_SCALE)
            a, p, cc, d, dr, cr, b_dr, b_cr = parsed[last_dr_idx]
            parsed[last_dr_idx] = (
                a,
                p,
                cc,
                d,
                dr,
                cr,
                quantize_currency(b_dr + adj, company.currency),
                b_cr,
            )
            total_base_debit = quantize_currency(total_base_debit + adj, company.currency)

    return fx_rate, total_debit, total_credit, total_base_debit, total_base_credit, parsed


async def get_entry(
    session: AsyncSession, actor: Actor, entry_id: UUID
) -> tuple[JournalEntry, list[JournalLine]]:
    entry = await session.get(JournalEntry, entry_id)
    if entry is None:
        await PolicyService.require(session, actor, "accounting.entry.read")
        raise NotFoundError("Journal entry not found.")
    await PolicyService.require(
        session, actor, "accounting.entry.read", company_id=entry.company_id
    )
    return entry, await _load_entry_lines(session, entry.id)


async def create_draft_entry(
    session: AsyncSession, actor: Actor, data: JournalEntryCreate
) -> tuple[JournalEntry, list[JournalLine]]:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=data.company_id
    )
    if data.idempotency_key:
        existing = await session.scalar(
            select(JournalEntry).where(JournalEntry.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            return existing, await _load_entry_lines(session, existing.id)

    company = await session.get(Company, data.company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    journal = await session.get(Journal, data.journal_id)
    if journal is None or not journal.is_active or journal.company_id != data.company_id:
        raise NotFoundError("Active journal not found for this company.")

    (
        fx_rate,
        total_debit,
        total_credit,
        total_base_debit,
        total_base_credit,
        parsed_lines,
    ) = await _prepare_entry_lines(
        session,
        company=company,
        entry_date=data.entry_date,
        currency=data.currency,
        raw_fx_rate=data.fx_rate,
        raw_lines=data.lines,
    )

    entry = JournalEntry(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        journal_id=data.journal_id,
        entry_date=data.entry_date,
        reference=data.reference,
        memo=data.memo,
        currency=data.currency,
        fx_rate=fx_rate,
        base_currency=company.currency,
        status="draft",
        total_debit=total_debit,
        total_credit=total_credit,
        total_base_debit=total_base_debit,
        total_base_credit=total_base_credit,
        created_by=actor.user_id,
        idempotency_key=data.idempotency_key,
    )
    session.add(entry)
    await session.flush()

    lines: list[JournalLine] = []
    for idx, (acct_id, party_id, cc_id, desc, dr, cr, b_dr, b_cr) in enumerate(
        parsed_lines, start=1
    ):
        row = JournalLine(
            tenant_id=actor.tenant_id,
            entry_id=entry.id,
            line_no=idx,
            account_id=acct_id,
            party_id=party_id,
            cost_center_id=cc_id,
            description=desc,
            debit=dr,
            credit=cr,
            base_debit=b_dr,
            base_credit=b_cr,
        )
        session.add(row)
        lines.append(row)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.entry.drafted",
        resource_type="journal_entry",
        resource_id=entry.id,
        payload={
            "total_debit": format(total_debit, "f"),
            "currency": entry.currency,
            "fx_rate": format(fx_rate, "f"),
            "total_base_debit": format(total_base_debit, "f"),
        },
    )
    await session.commit()
    return entry, lines


async def update_draft_entry(
    session: AsyncSession, actor: Actor, entry_id: UUID, data: JournalEntryUpdate
) -> tuple[JournalEntry, list[JournalLine]]:
    company_id = await session.scalar(
        select(JournalEntry.company_id).where(JournalEntry.id == entry_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "accounting.entry.draft")
        raise NotFoundError("Journal entry not found.")
    await PolicyService.require(session, actor, "accounting.entry.draft", company_id=company_id)

    entry = await session.scalar(
        select(JournalEntry).where(JournalEntry.id == entry_id).with_for_update()
    )
    if entry is None:
        raise NotFoundError("Journal entry not found.")
    if entry.status != "draft":
        raise ConflictError("Only draft journal entries can be edited.")
    company = await session.get(Company, entry.company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    if "entry_date" in data.model_fields_set and data.entry_date is not None:
        entry.entry_date = data.entry_date
    if "reference" in data.model_fields_set:
        entry.reference = data.reference
    if "memo" in data.model_fields_set:
        entry.memo = data.memo
    if "currency" in data.model_fields_set and data.currency is not None:
        entry.currency = data.currency

    if (
        data.lines is not None
        or "fx_rate" in data.model_fields_set
        or "currency" in data.model_fields_set
    ):
        if data.lines is not None:
            raw_lines = data.lines
        else:
            existing_lines = await _load_entry_lines(session, entry.id)
            raw_lines = [
                JournalLineInput(
                    account_id=ln.account_id,
                    party_id=ln.party_id,
                    cost_center_id=ln.cost_center_id,
                    description=ln.description,
                    debit=format(ln.debit, "f"),
                    credit=format(ln.credit, "f"),
                )
                for ln in existing_lines
            ]
        raw_fx = (
            data.fx_rate
            if "fx_rate" in data.model_fields_set
            else (format(entry.fx_rate, "f") if entry.currency != company.currency else None)
        )
        (
            fx_rate,
            total_debit,
            total_credit,
            total_base_debit,
            total_base_credit,
            parsed_lines,
        ) = await _prepare_entry_lines(
            session,
            company=company,
            entry_date=entry.entry_date,
            currency=entry.currency,
            raw_fx_rate=raw_fx,
            raw_lines=raw_lines,
        )
        entry.fx_rate = fx_rate
        entry.base_currency = company.currency
        entry.total_debit = total_debit
        entry.total_credit = total_credit
        entry.total_base_debit = total_base_debit
        entry.total_base_credit = total_base_credit
        await session.execute(delete(JournalLine).where(JournalLine.entry_id == entry.id))
        for idx, (acct_id, party_id, cc_id, desc, dr, cr, b_dr, b_cr) in enumerate(
            parsed_lines, start=1
        ):
            session.add(
                JournalLine(
                    tenant_id=actor.tenant_id,
                    entry_id=entry.id,
                    line_no=idx,
                    account_id=acct_id,
                    party_id=party_id,
                    cost_center_id=cc_id,
                    description=desc,
                    debit=dr,
                    credit=cr,
                    base_debit=b_dr,
                    base_credit=b_cr,
                )
            )

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.entry.updated",
        resource_type="journal_entry",
        resource_id=entry.id,
        payload={"total_debit": format(entry.total_debit, "f")},
    )
    await session.flush()
    lines = await _load_entry_lines(session, entry.id)
    await session.commit()
    return entry, lines


async def delete_draft_entry(session: AsyncSession, actor: Actor, entry_id: UUID) -> None:
    company_id = await session.scalar(
        select(JournalEntry.company_id).where(JournalEntry.id == entry_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "accounting.entry.draft")
        raise NotFoundError("Journal entry not found.")
    await PolicyService.require(session, actor, "accounting.entry.draft", company_id=company_id)

    entry = await session.scalar(
        select(JournalEntry).where(JournalEntry.id == entry_id).with_for_update()
    )
    if entry is None:
        raise NotFoundError("Journal entry not found.")
    if entry.status != "draft":
        raise ConflictError("Posted journal entries are immutable; reverse instead of deleting.")

    await session.delete(entry)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.entry.deleted",
        resource_type="journal_entry",
        resource_id=entry_id,
    )
    await session.commit()


async def post_entry(
    session: AsyncSession, actor: Actor, entry_id: UUID
) -> tuple[JournalEntry, list[JournalLine]]:
    company_id = await session.scalar(
        select(JournalEntry.company_id).where(JournalEntry.id == entry_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "accounting.entry.post")
        raise NotFoundError("Journal entry not found.")
    await PolicyService.require(session, actor, "accounting.entry.post", company_id=company_id)

    entry = await session.scalar(
        select(JournalEntry).where(JournalEntry.id == entry_id).with_for_update()
    )
    if entry is None:
        raise NotFoundError("Journal entry not found.")
    if entry.status == "posted":
        return entry, await _load_entry_lines(session, entry.id)
    company = await session.get(Company, entry.company_id)
    require_four_eyes = company.require_four_eyes if company is not None else True
    if require_four_eyes and entry.created_by == actor.user_id:
        raise ForbiddenError("A separate reviewer must post the journal entry.")

    await _require_open_period(session, entry.company_id, entry.entry_date)

    entry.entry_number = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=entry.company_id, doc_type="JE"
    )
    entry.status = "posted"
    entry.posted_by = actor.user_id
    entry.posted_at = datetime.now(UTC)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.entry.posted",
        resource_type="journal_entry",
        resource_id=entry.id,
        payload={"entry_number": entry.entry_number, "total": format(entry.total_debit, "f")},
    )
    lines = await _load_entry_lines(session, entry.id)
    await session.commit()
    return entry, lines


async def reverse_entry(
    session: AsyncSession,
    actor: Actor,
    entry_id: UUID,
    *,
    reversal_date: date,
    memo: str | None = None,
) -> tuple[JournalEntry, list[JournalLine]]:
    company_id = await session.scalar(
        select(JournalEntry.company_id).where(JournalEntry.id == entry_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "accounting.entry.post")
        raise NotFoundError("Journal entry not found.")
    await PolicyService.require(session, actor, "accounting.entry.post", company_id=company_id)

    orig = await session.scalar(
        select(JournalEntry).where(JournalEntry.id == entry_id).with_for_update()
    )
    if orig is None:
        raise NotFoundError("Journal entry not found.")
    if orig.status != "posted":
        raise ConflictError("Only posted journal entries can be reversed.")
    if orig.reversed_entry_id is not None:
        raise ConflictError("A reversing entry cannot itself be reversed.")

    existing_rev = await session.scalar(
        select(JournalEntry).where(JournalEntry.reversed_entry_id == orig.id)
    )
    if existing_rev is not None:
        return existing_rev, await _load_entry_lines(session, existing_rev.id)

    if reversal_date < orig.entry_date:
        raise ValidationError("Reversal date cannot precede the original entry date.")
    await _require_open_period(session, orig.company_id, reversal_date)

    orig_lines = await _load_entry_lines(session, orig.id)
    rev_num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=orig.company_id, doc_type="JE"
    )
    # Create as draft first (so line insert trigger allows inserts), then mark posted
    rev = JournalEntry(
        tenant_id=actor.tenant_id,
        company_id=orig.company_id,
        journal_id=orig.journal_id,
        entry_number=rev_num,
        entry_date=reversal_date,
        reference=orig.entry_number,
        memo=memo or f"Reversal of {orig.entry_number}",
        currency=orig.currency,
        fx_rate=orig.fx_rate,
        base_currency=orig.base_currency,
        status="draft",
        total_debit=orig.total_credit,
        total_credit=orig.total_debit,
        total_base_debit=orig.total_base_credit,
        total_base_credit=orig.total_base_debit,
        created_by=actor.user_id,
        reversed_entry_id=orig.id,
    )
    session.add(rev)
    await session.flush()

    rev_lines: list[JournalLine] = []
    for ln in orig_lines:
        row = JournalLine(
            tenant_id=actor.tenant_id,
            entry_id=rev.id,
            line_no=ln.line_no,
            account_id=ln.account_id,
            party_id=ln.party_id,
            cost_center_id=ln.cost_center_id,
            description=f"Reversal: {ln.description}" if ln.description else "Reversal",
            debit=ln.credit,
            credit=ln.debit,
            base_debit=ln.base_credit,
            base_credit=ln.base_debit,
        )
        session.add(row)
        rev_lines.append(row)
    await session.flush()

    rev.status = "posted"
    rev.posted_by = actor.user_id
    rev.posted_at = datetime.now(UTC)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.entry.reversed",
        resource_type="journal_entry",
        resource_id=rev.id,
        payload={"reversed_entry_id": str(orig.id), "entry_number": rev_num},
    )
    await session.commit()
    return rev, rev_lines


async def trial_balance(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    as_of: date | None = None,
    currency: str | None = None,
) -> TrialBalanceOut:
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    cutoff = as_of or datetime.now(UTC).date()

    accounts = list(
        (
            await session.scalars(
                select(Account).where(Account.company_id == company_id).order_by(Account.code.asc())
            )
        ).all()
    )

    # IAS 21: Aggregate base_debit/base_credit across all currencies (or filter by currency)
    tb_filters: list[ColumnElement[bool]] = [
        JournalEntry.company_id == company_id,
        JournalEntry.status == "posted",
        JournalEntry.entry_date <= cutoff,
    ]
    if currency is not None and currency.strip().upper() != company.currency:
        tb_filters.append(JournalEntry.currency == currency.strip().upper())
        dr_col = JournalLine.debit
        cr_col = JournalLine.credit
    else:
        dr_col = JournalLine.base_debit
        cr_col = JournalLine.base_credit

    agg_q = (
        select(
            JournalLine.account_id,
            func.coalesce(func.sum(dr_col), 0),
            func.coalesce(func.sum(cr_col), 0),
        )
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(*tb_filters)
        .group_by(JournalLine.account_id)
    )
    sums = {
        acct_id: (
            Decimal(str(dr)).quantize(MONEY_SCALE),
            Decimal(str(cr)).quantize(MONEY_SCALE),
        )
        for acct_id, dr, cr in (await session.execute(agg_q)).all()
    }

    rows: list[TrialBalanceRow] = []
    grand_dr = Decimal("0")
    grand_cr = Decimal("0")
    for acct in accounts:
        dr, cr = sums.get(
            acct.id, (Decimal("0").quantize(MONEY_SCALE), Decimal("0").quantize(MONEY_SCALE))
        )
        grand_dr += dr
        grand_cr += cr
        rows.append(
            TrialBalanceRow(
                account_id=acct.id,
                code=acct.code,
                name=acct.name,
                account_type=acct.account_type,
                total_debit=dr,
                total_credit=cr,
                net_balance=(dr - cr).quantize(MONEY_SCALE),
            )
        )
    return TrialBalanceOut(
        company_id=company_id,
        as_of=cutoff,
        total_debit=grand_dr.quantize(MONEY_SCALE),
        total_credit=grand_cr.quantize(MONEY_SCALE),
        rows=rows,
    )


async def account_activity(
    session: AsyncSession,
    actor: Actor,
    account_id: UUID,
    *,
    as_of: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AccountActivityRow], int]:
    acct = await session.get(Account, account_id)
    if acct is None:
        raise NotFoundError("Account not found.")
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=acct.company_id)
    cutoff = as_of or datetime.now(UTC).date()
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    base_filters = (
        JournalLine.account_id == account_id,
        JournalEntry.status == "posted",
        JournalEntry.entry_date <= cutoff,
    )
    count_q = (
        select(func.count(JournalLine.id))
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(*base_filters)
    )
    total = int((await session.scalar(count_q)) or 0)

    rows_q = (
        select(JournalEntry, JournalLine)
        .join(
            JournalLine,
            (JournalLine.tenant_id == JournalEntry.tenant_id)
            & (JournalLine.entry_id == JournalEntry.id),
        )
        .where(*base_filters)
        .order_by(JournalEntry.entry_date.desc(), JournalEntry.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        AccountActivityRow(
            entry_id=entry.id,
            entry_number=entry.entry_number,
            entry_date=entry.entry_date,
            reference=entry.reference,
            currency=entry.currency,
            fx_rate=entry.fx_rate,
            description=line.description,
            debit=line.debit,
            credit=line.credit,
            base_debit=line.base_debit,
            base_credit=line.base_credit,
        )
        for entry, line in (await session.execute(rows_q)).all()
    ]
    return items, total


async def financial_statements(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> FinancialStatementsOut:
    """Compute Profit & Loss (date_from..date_to) and Balance Sheet (as of date_to)."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    end = date_to or datetime.now(UTC).date()
    start = date_from or date(end.year, 1, 1)
    if end < start:
        raise ValidationError("date_to must be on or after date_from.")

    accounts = list(
        (
            await session.scalars(
                select(Account).where(Account.company_id == company_id).order_by(Account.code.asc())
            )
        ).all()
    )
    zero = Decimal("0").quantize(MONEY_SCALE)

    # 1. Period sums for P&L in company functional currency (IAS 21: all currencies via base_*)
    pnl_q = (
        select(
            JournalLine.account_id,
            func.coalesce(func.sum(JournalLine.base_debit), 0),
            func.coalesce(func.sum(JournalLine.base_credit), 0),
        )
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            JournalEntry.company_id == company_id,
            JournalEntry.status == "posted",
            JournalEntry.entry_date >= start,
            JournalEntry.entry_date <= end,
        )
        .group_by(JournalLine.account_id)
    )
    pnl_sums = {
        acct_id: (Decimal(str(dr)).quantize(MONEY_SCALE), Decimal(str(cr)).quantize(MONEY_SCALE))
        for acct_id, dr, cr in (await session.execute(pnl_q)).all()
    }

    # 2. Cumulative sums for Balance Sheet in company functional currency (all currencies)
    bs_q = (
        select(
            JournalLine.account_id,
            func.coalesce(func.sum(JournalLine.base_debit), 0),
            func.coalesce(func.sum(JournalLine.base_credit), 0),
        )
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            JournalEntry.company_id == company_id,
            JournalEntry.status == "posted",
            JournalEntry.entry_date <= end,
        )
        .group_by(JournalLine.account_id)
    )
    bs_sums = {
        acct_id: (Decimal(str(dr)).quantize(MONEY_SCALE), Decimal(str(cr)).quantize(MONEY_SCALE))
        for acct_id, dr, cr in (await session.execute(bs_q)).all()
    }

    revenues: list[StatementLineOut] = []
    expenses: list[StatementLineOut] = []
    total_revenue = zero
    total_expense = zero

    assets: list[StatementLineOut] = []
    liabilities: list[StatementLineOut] = []
    equity: list[StatementLineOut] = []
    total_assets = zero
    total_liabilities = zero
    total_equity = zero
    cum_revenue = zero
    cum_expense = zero

    for acct in accounts:
        p_dr, p_cr = pnl_sums.get(acct.id, (zero, zero))
        c_dr, c_cr = bs_sums.get(acct.id, (zero, zero))

        if acct.account_type == "revenue":
            bal = (p_cr - p_dr).quantize(MONEY_SCALE)
            if bal != zero:
                revenues.append(
                    StatementLineOut(
                        account_id=acct.id, code=acct.code, name=acct.name, balance=bal
                    )
                )
            total_revenue += bal
            cum_revenue += (c_cr - c_dr).quantize(MONEY_SCALE)
        elif acct.account_type == "expense":
            bal = (p_dr - p_cr).quantize(MONEY_SCALE)
            if bal != zero:
                expenses.append(
                    StatementLineOut(
                        account_id=acct.id, code=acct.code, name=acct.name, balance=bal
                    )
                )
            total_expense += bal
            cum_expense += (c_dr - c_cr).quantize(MONEY_SCALE)
        elif acct.account_type == "asset":
            bal = (c_dr - c_cr).quantize(MONEY_SCALE)
            if bal != zero:
                assets.append(
                    StatementLineOut(
                        account_id=acct.id, code=acct.code, name=acct.name, balance=bal
                    )
                )
            total_assets += bal
        elif acct.account_type == "liability":
            bal = (c_cr - c_dr).quantize(MONEY_SCALE)
            if bal != zero:
                liabilities.append(
                    StatementLineOut(
                        account_id=acct.id, code=acct.code, name=acct.name, balance=bal
                    )
                )
            total_liabilities += bal
        elif acct.account_type == "equity":
            bal = (c_cr - c_dr).quantize(MONEY_SCALE)
            if bal != zero:
                equity.append(
                    StatementLineOut(
                        account_id=acct.id, code=acct.code, name=acct.name, balance=bal
                    )
                )
            total_equity += bal

    total_revenue = total_revenue.quantize(MONEY_SCALE)
    total_expense = total_expense.quantize(MONEY_SCALE)
    net_income = (total_revenue - total_expense).quantize(MONEY_SCALE)

    total_assets = total_assets.quantize(MONEY_SCALE)
    total_liabilities = total_liabilities.quantize(MONEY_SCALE)
    total_equity = total_equity.quantize(MONEY_SCALE)
    current_earnings = (cum_revenue - cum_expense).quantize(MONEY_SCALE)
    total_liab_eq = (total_liabilities + total_equity + current_earnings).quantize(MONEY_SCALE)

    return FinancialStatementsOut(
        company_id=company_id,
        currency=company.currency,
        income_statement=IncomeStatementOut(
            date_from=start,
            date_to=end,
            revenues=revenues,
            expenses=expenses,
            total_revenue=total_revenue,
            total_expense=total_expense,
            net_income=net_income,
        ),
        balance_sheet=BalanceSheetOut(
            as_of=end,
            assets=assets,
            liabilities=liabilities,
            equity=equity,
            total_assets=total_assets,
            total_liabilities=total_liabilities,
            total_equity=total_equity,
            current_earnings=current_earnings,
            total_liabilities_and_equity=total_liab_eq,
            is_balanced=(total_assets == total_liab_eq),
        ),
    )
