"""Official Financial & Accounting Reports: General Ledger, Cash Flow (IAS 7), Akt Sverki."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import field_serializer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.errors import NotFoundError, ValidationError
from corebase.core.models import Company, Party
from corebase.core.money import MONEY_SCALE, quantize_currency
from corebase.core.pdf import render_document_pdf
from corebase.core.policy import Actor, PolicyService
from corebase.core.schemas import StrictOutput
from corebase.modules.accounting.models import Account, CostCenter, JournalEntry, JournalLine

ZERO = Decimal("0").quantize(MONEY_SCALE)


class GeneralLedgerRow(StrictOutput):
    account_id: UUID
    code: str
    name: str
    account_type: str
    opening_balance: Decimal
    period_debit: Decimal
    period_credit: Decimal
    closing_balance: Decimal

    @field_serializer("opening_balance", "period_debit", "period_credit", "closing_balance")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class GeneralLedgerOut(StrictOutput):
    company_id: UUID
    currency: str
    date_from: date
    date_to: date
    rows: list[GeneralLedgerRow]


class CashFlowOut(StrictOutput):
    company_id: UUID
    currency: str
    date_from: date
    date_to: date
    opening_cash: Decimal
    operating_cash_flow: Decimal
    investing_cash_flow: Decimal
    financing_cash_flow: Decimal
    net_cash_change: Decimal
    closing_cash: Decimal

    @field_serializer(
        "opening_cash",
        "operating_cash_flow",
        "investing_cash_flow",
        "financing_cash_flow",
        "net_cash_change",
        "closing_cash",
    )
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class ReconciliationLineOut(StrictOutput):
    entry_date: date
    entry_number: str | None
    reference: str | None
    description: str
    debit: Decimal
    credit: Decimal
    running_balance: Decimal

    @field_serializer("debit", "credit", "running_balance")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class ReconciliationActOut(StrictOutput):
    company_id: UUID
    company_name: str
    party_id: UUID
    party_name: str
    currency: str
    date_from: date
    date_to: date
    opening_balance: Decimal
    total_debit: Decimal
    total_credit: Decimal
    closing_balance: Decimal
    lines: list[ReconciliationLineOut]

    @field_serializer("opening_balance", "total_debit", "total_credit", "closing_balance")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


async def general_ledger(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> GeneralLedgerOut:
    """General Ledger (Baş Kitab): opening, period debit/credit, closing per account."""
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

    open_q = (
        select(
            JournalLine.account_id,
            func.coalesce(func.sum(JournalLine.base_debit - JournalLine.base_credit), 0),
        )
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            JournalEntry.company_id == company_id,
            JournalEntry.status == "posted",
            JournalEntry.entry_date < start,
        )
        .group_by(JournalLine.account_id)
    )
    open_map = {
        aid: quantize_currency(Decimal(str(val)), company.currency)
        for aid, val in (await session.execute(open_q)).all()
    }

    per_q = (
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
    per_map = {
        aid: (
            quantize_currency(Decimal(str(dr)), company.currency),
            quantize_currency(Decimal(str(cr)), company.currency),
        )
        for aid, dr, cr in (await session.execute(per_q)).all()
    }

    rows: list[GeneralLedgerRow] = []
    for acct in accounts:
        op_bal = open_map.get(acct.id, ZERO)
        p_dr, p_cr = per_map.get(acct.id, (ZERO, ZERO))
        cl_bal = quantize_currency(op_bal + p_dr - p_cr, company.currency)
        if op_bal == ZERO and p_dr == ZERO and p_cr == ZERO:
            continue
        rows.append(
            GeneralLedgerRow(
                account_id=acct.id,
                code=acct.code,
                name=acct.name,
                account_type=acct.account_type,
                opening_balance=op_bal,
                period_debit=p_dr,
                period_credit=p_cr,
                closing_balance=cl_bal,
            )
        )
    return GeneralLedgerOut(
        company_id=company_id,
        currency=company.currency,
        date_from=start,
        date_to=end,
        rows=rows,
    )


async def cash_flow_statement(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> CashFlowOut:
    """Direct Cash Flow Statement (IAS 7) classifying cash/bank entries (221-225, 101)."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    end = date_to or datetime.now(UTC).date()
    start = date_from or date(end.year, 1, 1)
    if end < start:
        raise ValidationError("date_to must be on or after date_from.")

    accounts = {
        a.id: a
        for a in (
            await session.scalars(select(Account).where(Account.company_id == company_id))
        ).all()
    }
    cash_ids = {
        aid
        for aid, a in accounts.items()
        if a.code.startswith(("221", "222", "223", "224", "225")) or a.code == "101"
    }

    if not cash_ids:
        return CashFlowOut(
            company_id=company_id,
            currency=company.currency,
            date_from=start,
            date_to=end,
            opening_cash=ZERO,
            operating_cash_flow=ZERO,
            investing_cash_flow=ZERO,
            financing_cash_flow=ZERO,
            net_cash_change=ZERO,
            closing_cash=ZERO,
        )

    opening_raw = await session.scalar(
        select(func.coalesce(func.sum(JournalLine.base_debit - JournalLine.base_credit), 0))
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            JournalEntry.company_id == company_id,
            JournalEntry.status == "posted",
            JournalEntry.entry_date < start,
            JournalLine.account_id.in_(cash_ids),
        )
    )
    opening_cash = quantize_currency(Decimal(str(opening_raw or 0)), company.currency)

    # Fetch posted entries touching cash accounts in [start, end]
    cash_entry_ids = list(
        (
            await session.scalars(
                select(JournalEntry.id)
                .join(
                    JournalLine,
                    (JournalLine.tenant_id == JournalEntry.tenant_id)
                    & (JournalLine.entry_id == JournalEntry.id),
                )
                .where(
                    JournalEntry.company_id == company_id,
                    JournalEntry.status == "posted",
                    JournalEntry.entry_date >= start,
                    JournalEntry.entry_date <= end,
                    JournalLine.account_id.in_(cash_ids),
                )
                .distinct()
            )
        ).all()
    )

    operating = ZERO
    investing = ZERO
    financing = ZERO
    if cash_entry_ids:
        all_lines = (
            await session.scalars(
                select(JournalLine).where(JournalLine.entry_id.in_(cash_entry_ids))
            )
        ).all()
        by_entry: dict[UUID, list[JournalLine]] = {}
        for ln in all_lines:
            by_entry.setdefault(ln.entry_id, []).append(ln)

        for entry_lines in by_entry.values():
            cash_delta = sum(
                (ln.base_debit - ln.base_credit for ln in entry_lines if ln.account_id in cash_ids),
                ZERO,
            )
            if cash_delta == ZERO:
                continue
            counter_codes = [
                accounts[ln.account_id].code
                for ln in entry_lines
                if ln.account_id not in cash_ids and ln.account_id in accounts
            ]
            if any(c.startswith(("10", "11", "15")) for c in counter_codes):
                investing = quantize_currency(investing + cash_delta, company.currency)
            elif any(c.startswith(("30", "31", "344", "40", "50", "534")) for c in counter_codes):
                financing = quantize_currency(financing + cash_delta, company.currency)
            else:
                operating = quantize_currency(operating + cash_delta, company.currency)

    net_change = quantize_currency(operating + investing + financing, company.currency)
    closing_cash = quantize_currency(opening_cash + net_change, company.currency)
    return CashFlowOut(
        company_id=company_id,
        currency=company.currency,
        date_from=start,
        date_to=end,
        opening_cash=opening_cash,
        operating_cash_flow=operating,
        investing_cash_flow=investing,
        financing_cash_flow=financing,
        net_cash_change=net_change,
        closing_cash=closing_cash,
    )


async def reconciliation_act(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    party_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> ReconciliationActOut:
    """Counterparty Reconciliation Act (Akt Sverki) from posted GL party lines."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    party = await session.get(Party, party_id)
    if party is None:
        raise NotFoundError("Party not found.")
    end = date_to or datetime.now(UTC).date()
    start = date_from or date(end.year, 1, 1)
    if end < start:
        raise ValidationError("date_to must be on or after date_from.")

    open_raw = await session.scalar(
        select(func.coalesce(func.sum(JournalLine.base_debit - JournalLine.base_credit), 0))
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            JournalEntry.company_id == company_id,
            JournalEntry.status == "posted",
            JournalEntry.entry_date < start,
            JournalLine.party_id == party_id,
        )
    )
    opening_bal = quantize_currency(Decimal(str(open_raw or 0)), company.currency)

    rows_q = (
        select(JournalEntry, JournalLine)
        .join(
            JournalLine,
            (JournalLine.tenant_id == JournalEntry.tenant_id)
            & (JournalLine.entry_id == JournalEntry.id),
        )
        .where(
            JournalEntry.company_id == company_id,
            JournalEntry.status == "posted",
            JournalEntry.entry_date >= start,
            JournalEntry.entry_date <= end,
            JournalLine.party_id == party_id,
        )
        .order_by(
            JournalEntry.entry_date.asc(), JournalEntry.created_at.asc(), JournalLine.line_no.asc()
        )
    )
    running = opening_bal
    tot_dr = ZERO
    tot_cr = ZERO
    lines: list[ReconciliationLineOut] = []
    for entry, line in (await session.execute(rows_q)).all():
        dr = quantize_currency(line.base_debit, company.currency)
        cr = quantize_currency(line.base_credit, company.currency)
        tot_dr = quantize_currency(tot_dr + dr, company.currency)
        tot_cr = quantize_currency(tot_cr + cr, company.currency)
        running = quantize_currency(running + dr - cr, company.currency)
        lines.append(
            ReconciliationLineOut(
                entry_date=entry.entry_date,
                entry_number=entry.entry_number,
                reference=entry.reference,
                description=line.description,
                debit=dr,
                credit=cr,
                running_balance=running,
            )
        )

    return ReconciliationActOut(
        company_id=company_id,
        company_name=company.name,
        party_id=party_id,
        party_name=party.name,
        currency=company.currency,
        date_from=start,
        date_to=end,
        opening_balance=opening_bal,
        total_debit=tot_dr,
        total_credit=tot_cr,
        closing_balance=running,
        lines=lines,
    )


def render_reconciliation_act_pdf(act: ReconciliationActOut) -> bytes:
    """Render official printable Uzlesme Akti (Akt Sverki) PDF."""
    return render_document_pdf(
        title="RECONCILIATION ACT (UZLESME AKTI)",
        subtitle=f"{act.company_name} <-> {act.party_name}",
        meta_pairs=[
            ("Company", act.company_name),
            ("Counterparty", act.party_name),
            ("Period", f"{act.date_from.isoformat()} to {act.date_to.isoformat()}"),
            ("Currency", act.currency),
            ("Opening Balance", f"{act.opening_balance:.2f} {act.currency}"),
        ],
        columns=[
            ("Date", 65),
            ("Ref", 80),
            ("Description", 165),
            ("Debit", 65),
            ("Credit", 65),
            ("Balance", 65),
        ],
        rows=[
            [
                ln.entry_date.isoformat(),
                ln.reference or ln.entry_number or "-",
                ln.description,
                f"{ln.debit:.2f}",
                f"{ln.credit:.2f}",
                f"{ln.running_balance:.2f}",
            ]
            for ln in act.lines
        ],
        totals=[
            ("Opening Balance", f"{act.opening_balance:.2f} {act.currency}"),
            ("Period Debit", f"{act.total_debit:.2f} {act.currency}"),
            ("Period Credit", f"{act.total_credit:.2f} {act.currency}"),
            ("Closing Balance", f"{act.closing_balance:.2f} {act.currency}"),
        ],
        footer="Signed & stamped by both parties — CoreBase ERP",
    )


class CostCenterPnlRow(StrictOutput):
    cost_center_id: UUID | None
    code: str
    name: str
    revenue: Decimal
    expenses: Decimal
    net_profit: Decimal

    @field_serializer("revenue", "expenses", "net_profit")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class CostCenterPnlOut(StrictOutput):
    company_id: UUID
    currency: str
    date_from: date
    date_to: date
    rows: list[CostCenterPnlRow]


async def cost_center_pnl(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> CostCenterPnlOut:
    """Profit & Loss breakdown grouped by Cost Center (project / branch / department)."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    end = date_to or datetime.now(UTC).date()
    start = date_from or date(end.year, 1, 1)

    ccs = {
        c.id: c
        for c in (
            await session.scalars(select(CostCenter).where(CostCenter.company_id == company_id))
        ).all()
    }
    q = (
        select(
            JournalLine.cost_center_id,
            Account.account_type,
            func.coalesce(func.sum(JournalLine.base_debit), 0),
            func.coalesce(func.sum(JournalLine.base_credit), 0),
        )
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .join(
            Account,
            (Account.tenant_id == JournalLine.tenant_id) & (Account.id == JournalLine.account_id),
        )
        .where(
            JournalEntry.company_id == company_id,
            JournalEntry.status == "posted",
            JournalEntry.entry_date >= start,
            JournalEntry.entry_date <= end,
            Account.account_type.in_(("revenue", "expense")),
        )
        .group_by(JournalLine.cost_center_id, Account.account_type)
    )
    buckets: dict[UUID | None, list[Decimal]] = {}
    for cc_id, atype, dr, cr in (await session.execute(q)).all():
        rev, exp = buckets.get(cc_id, [ZERO, ZERO])
        if atype == "revenue":
            rev += quantize_currency(Decimal(str(cr)) - Decimal(str(dr)), company.currency)
        else:
            exp += quantize_currency(Decimal(str(dr)) - Decimal(str(cr)), company.currency)
        buckets[cc_id] = [rev, exp]

    rows: list[CostCenterPnlRow] = []
    for cc_id, (rev, exp) in buckets.items():
        cc = ccs.get(cc_id) if cc_id else None
        rows.append(
            CostCenterPnlRow(
                cost_center_id=cc_id,
                code=cc.code if cc else "UNASSIGNED",
                name=cc.name if cc else "Unassigned",
                revenue=quantize_currency(rev, company.currency),
                expenses=quantize_currency(exp, company.currency),
                net_profit=quantize_currency(rev - exp, company.currency),
            )
        )
    rows.sort(key=lambda r: r.code)
    return CostCenterPnlOut(
        company_id=company_id,
        currency=company.currency,
        date_from=start,
        date_to=end,
        rows=rows,
    )
