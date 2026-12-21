"""Accounting defaults, FX rate resolution, IAS 21 FX revaluation & Year-End Close."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.policy import Actor, PolicyService
from corebase.modules.accounting.models import (
    Account,
    CbarRate,
    CompanyAccountingDefaults,
    Journal,
    JournalEntry,
    JournalLine,
)
from corebase.modules.accounting.schemas import (
    CloseFiscalYearRequest,
    CompanyAccountingDefaultsUpdate,
    FxRateUpsert,
    FxRevaluationRequest,
)

ZERO = Decimal("0").quantize(MONEY_SCALE)
ONE = Decimal("1").quantize(MONEY_SCALE)

# Standard Azerbaijan MMUS / IFRS CoA code mapping for one-click auto-configuration
_AZ_DEFAULT_CODES: dict[str, tuple[str, ...]] = {
    "ar_account_id": ("211",),
    "ap_account_id": ("531",),
    "output_vat_account_id": ("521",),
    "input_vat_account_id": ("241",),
    "vat_deposit_account_id": ("226",),
    "cash_account_id": ("221", "101"),
    "bank_account_id": ("223",),
    "inventory_account_id": ("205",),
    "cogs_account_id": ("701",),
    "revenue_account_id": ("601",),
    "expense_account_id": ("721", "711"),
    "fx_gain_account_id": ("611", "601"),
    "fx_loss_account_id": ("731", "721"),
    "income_summary_account_id": ("801",),
    "retained_earnings_account_id": ("341",),
}


async def resolve_fx_rate(
    session: AsyncSession,
    *,
    currency: str,
    base_currency: str,
    on_date: date,
) -> Decimal | None:
    """Resolve official FX rate (1 unit of ``currency`` in ``base_currency``) on or before date."""
    ccy = currency.strip().upper()
    base = base_currency.strip().upper()
    if ccy == base:
        return ONE

    async def _azn_rate(code: str) -> Decimal | None:
        if code == "AZN":
            return ONE
        return await session.scalar(
            select(CbarRate.rate_per_unit)
            .where(CbarRate.currency_code == code, CbarRate.rate_date <= on_date)
            .order_by(CbarRate.rate_date.desc())
            .limit(1)
        )

    ccy_azn = await _azn_rate(ccy)
    base_azn = await _azn_rate(base)
    if ccy_azn is None or base_azn is None or base_azn <= ZERO:
        return None
    return (ccy_azn / base_azn).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)


async def upsert_fx_rate(session: AsyncSession, actor: Actor, data: FxRateUpsert) -> CbarRate:
    """Save or update an official/manual daily exchange rate into ``cbar_rates``."""
    await PolicyService.require(session, actor, "accounting.setup.write")
    val_azn = parse_exact_decimal(data.value_azn).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    rate_per_unit = (val_azn / Decimal(data.nominal)).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    now = datetime.now(UTC)
    stmt = (
        pg_insert(CbarRate)
        .values(
            rate_date=data.rate_date,
            currency_code=data.currency_code,
            nominal=data.nominal,
            value_azn=val_azn,
            rate_per_unit=rate_per_unit,
            fetched_at=now,
        )
        .on_conflict_do_update(
            index_elements=["rate_date", "currency_code"],
            set_={
                "nominal": data.nominal,
                "value_azn": val_azn,
                "rate_per_unit": rate_per_unit,
                "fetched_at": now,
            },
        )
    )
    await session.execute(stmt)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.fx_rate.upserted",
        resource_type="cbar_rate",
        resource_id=f"{data.rate_date.isoformat()}:{data.currency_code}",
        payload={"rate_per_unit": format(rate_per_unit, "f")},
    )
    await session.commit()
    row = await session.get(CbarRate, (data.rate_date, data.currency_code))
    if row is None:
        raise NotFoundError("FX rate could not be reloaded.")
    return row


async def get_defaults(
    session: AsyncSession, actor: Actor, company_id: UUID
) -> CompanyAccountingDefaults | None:
    await PolicyService.require(session, actor, "accounting.setup.read", company_id=company_id)
    return await session.scalar(
        select(CompanyAccountingDefaults).where(CompanyAccountingDefaults.company_id == company_id)
    )


async def upsert_defaults(
    session: AsyncSession, actor: Actor, data: CompanyAccountingDefaultsUpdate
) -> CompanyAccountingDefaults:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")

    row = await session.scalar(
        select(CompanyAccountingDefaults)
        .where(CompanyAccountingDefaults.company_id == data.company_id)
        .with_for_update()
    )
    if row is None:
        row = CompanyAccountingDefaults(
            tenant_id=actor.tenant_id,
            company_id=data.company_id,
        )
        session.add(row)

    for field in (
        "auto_post_enabled",
        "auto_post_mode",
        "default_journal_id",
        "ar_account_id",
        "ap_account_id",
        "output_vat_account_id",
        "input_vat_account_id",
        "vat_deposit_account_id",
        "cash_account_id",
        "bank_account_id",
        "inventory_account_id",
        "cogs_account_id",
        "revenue_account_id",
        "expense_account_id",
        "fx_gain_account_id",
        "fx_loss_account_id",
        "income_summary_account_id",
        "retained_earnings_account_id",
    ):
        setattr(row, field, getattr(data, field))
    row.updated_at = datetime.now(UTC)

    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.defaults.saved",
        resource_type="company_accounting_defaults",
        resource_id=row.id,
        payload={
            "company_id": str(data.company_id),
            "auto_post_enabled": row.auto_post_enabled,
            "auto_post_mode": row.auto_post_mode,
        },
    )
    await session.commit()
    return row


async def auto_configure_defaults(
    session: AsyncSession,
    actor: Actor,
    company_id: UUID,
    *,
    auto_post_enabled: bool = True,
    auto_post_mode: str = "draft",
) -> CompanyAccountingDefaults:
    """Auto-map a company's CoA codes (AZ MMUS / IFRS) into CompanyAccountingDefaults."""
    await PolicyService.require(session, actor, "accounting.setup.write", company_id=company_id)
    if await session.get(Company, company_id) is None:
        raise NotFoundError("Company not found.")

    accts = {
        a.code: a.id
        for a in (
            await session.scalars(
                select(Account).where(Account.company_id == company_id, Account.is_active.is_(True))
            )
        ).all()
    }
    journal = await session.scalar(
        select(Journal)
        .where(Journal.company_id == company_id, Journal.is_active.is_(True))
        .order_by(Journal.code.asc())
        .limit(1)
    )

    row = await session.scalar(
        select(CompanyAccountingDefaults)
        .where(CompanyAccountingDefaults.company_id == company_id)
        .with_for_update()
    )
    if row is None:
        row = CompanyAccountingDefaults(
            tenant_id=actor.tenant_id,
            company_id=company_id,
        )
        session.add(row)

    row.auto_post_enabled = auto_post_enabled
    row.auto_post_mode = auto_post_mode if auto_post_mode in ("draft", "posted") else "draft"
    if journal is not None:
        row.default_journal_id = journal.id
    for field, codes in _AZ_DEFAULT_CODES.items():
        for code in codes:
            if code in accts:
                setattr(row, field, accts[code])
                break
    row.updated_at = datetime.now(UTC)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.defaults.auto_configured",
        resource_type="company_accounting_defaults",
        resource_id=row.id,
        payload={"company_id": str(company_id)},
    )
    await session.commit()
    return row


async def run_fx_revaluation(
    session: AsyncSession, actor: Actor, data: FxRevaluationRequest
) -> tuple[JournalEntry, list[JournalLine]]:
    """IAS 21 Unrealized FX Revaluation on foreign-currency monetary accounts as of ``as_of``."""
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=data.company_id
    )
    company = await session.get(Company, data.company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    journal = await session.get(Journal, data.journal_id)
    if journal is None or not journal.is_active or journal.company_id != data.company_id:
        raise NotFoundError("Active journal not found for this company.")

    defaults = await session.scalar(
        select(CompanyAccountingDefaults).where(
            CompanyAccountingDefaults.company_id == data.company_id
        )
    )
    fx_gain_id = data.fx_gain_account_id or (defaults.fx_gain_account_id if defaults else None)
    fx_loss_id = data.fx_loss_account_id or (defaults.fx_loss_account_id if defaults else None)
    if fx_gain_id is None or fx_loss_id is None:
        raise ValidationError(
            "Configure fx_gain_account_id and fx_loss_account_id before running FX revaluation."
        )

    # Aggregate open balances by (account_id, entry.currency) for foreign-currency posted entries
    q = (
        select(
            Account.id,
            Account.code,
            Account.name,
            Account.account_type,
            JournalEntry.currency,
            func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0),
            func.coalesce(func.sum(JournalLine.base_debit - JournalLine.base_credit), 0),
        )
        .join(
            JournalLine,
            (JournalLine.tenant_id == Account.tenant_id) & (JournalLine.account_id == Account.id),
        )
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            Account.company_id == data.company_id,
            Account.account_type.in_(("asset", "liability")),
            JournalEntry.status == "posted",
            JournalEntry.currency != company.currency,
            JournalEntry.entry_date <= data.as_of,
        )
        .group_by(
            Account.id, Account.code, Account.name, Account.account_type, JournalEntry.currency
        )
    )
    groups = (await session.execute(q)).all()
    if not groups:
        raise ConflictError("No foreign-currency monetary balances found to revalue.")

    reval_lines: list[tuple[UUID, str, Decimal, Decimal]] = []
    net_gain = ZERO
    for acct_id, code, name, _acct_type, ccy, raw_fc_net, raw_base_net in groups:
        fc_net = Decimal(str(raw_fc_net)).quantize(MONEY_SCALE)
        if fc_net == ZERO:
            continue
        book_base = Decimal(str(raw_base_net)).quantize(MONEY_SCALE)
        closing_rate = await resolve_fx_rate(
            session, currency=ccy, base_currency=company.currency, on_date=data.as_of
        )
        if closing_rate is None:
            raise ValidationError(
                f"No FX rate found for {ccy}/{company.currency} on or before "
                f"{data.as_of.isoformat()}."
            )
        revalued_base = quantize_currency(fc_net * closing_rate, company.currency)
        diff = quantize_currency(revalued_base - book_base, company.currency)
        if diff == ZERO:
            continue
        desc = f"FX revaluation {code} {name} ({ccy} @ {format(closing_rate, 'f')})"
        if diff > ZERO:
            reval_lines.append((acct_id, desc, diff, ZERO))
            net_gain = quantize_currency(net_gain + diff, company.currency)
        else:
            abs_d = abs(diff).quantize(MONEY_SCALE)
            reval_lines.append((acct_id, desc, ZERO, abs_d))
            net_gain = quantize_currency(net_gain - abs_d, company.currency)

    if not reval_lines:
        raise ConflictError("Foreign-currency balances have zero unrealized FX difference.")

    if net_gain > ZERO:
        reval_lines.append(
            (fx_gain_id, f"Unrealized FX Gain as of {data.as_of.isoformat()}", ZERO, net_gain)
        )
    elif net_gain < ZERO:
        reval_lines.append(
            (fx_loss_id, f"Unrealized FX Loss as of {data.as_of.isoformat()}", abs(net_gain), ZERO)
        )

    tot_dr = quantize_currency(sum((dr for _, _, dr, _ in reval_lines), ZERO), company.currency)
    tot_cr = quantize_currency(sum((cr for _, _, _, cr in reval_lines), ZERO), company.currency)

    entry = JournalEntry(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        journal_id=data.journal_id,
        entry_date=data.as_of,
        reference=f"FX-REVAL-{data.as_of.isoformat()}",
        memo=data.memo or f"IAS 21 Unrealized FX Revaluation as of {data.as_of.isoformat()}",
        currency=company.currency,
        fx_rate=ONE,
        base_currency=company.currency,
        status="draft",
        total_debit=tot_dr,
        total_credit=tot_cr,
        total_base_debit=tot_dr,
        total_base_credit=tot_cr,
        created_by=actor.user_id,
    )
    session.add(entry)
    await session.flush()

    lines: list[JournalLine] = []
    for idx, (acct_id, desc, dr, cr) in enumerate(reval_lines, start=1):
        jl = JournalLine(
            tenant_id=actor.tenant_id,
            entry_id=entry.id,
            line_no=idx,
            account_id=acct_id,
            description=desc,
            debit=dr,
            credit=cr,
            base_debit=dr,
            base_credit=cr,
        )
        session.add(jl)
        lines.append(jl)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.fx_revaluation.drafted",
        resource_type="journal_entry",
        resource_id=entry.id,
        payload={"as_of": data.as_of.isoformat(), "total": format(tot_dr, "f")},
    )
    await session.commit()
    return entry, lines


async def close_fiscal_year(
    session: AsyncSession, actor: Actor, data: CloseFiscalYearRequest
) -> tuple[JournalEntry, list[JournalLine]]:
    """Close revenue (6xx) and expense (7xx) accounts into Retained Earnings (341 / 801)."""
    await PolicyService.require(session, actor, "accounting.entry.post", company_id=data.company_id)
    if data.date_to < data.date_from:
        raise ValidationError("date_to must be on or after date_from.")
    company = await session.get(Company, data.company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    journal = await session.get(Journal, data.journal_id)
    if journal is None or not journal.is_active or journal.company_id != data.company_id:
        raise NotFoundError("Active journal not found for this company.")

    # Block year-end close if open draft entries remain in the fiscal year range
    draft_count = int(
        (
            await session.scalar(
                select(func.count(JournalEntry.id)).where(
                    JournalEntry.company_id == data.company_id,
                    JournalEntry.status == "draft",
                    JournalEntry.entry_date >= data.date_from,
                    JournalEntry.entry_date <= data.date_to,
                )
            )
        )
        or 0
    )
    if draft_count > 0:
        raise ConflictError(
            f"Cannot close fiscal year while {draft_count} draft journal entry(ies) remain open."
        )

    defaults = await session.scalar(
        select(CompanyAccountingDefaults).where(
            CompanyAccountingDefaults.company_id == data.company_id
        )
    )
    retained_id = data.retained_earnings_account_id or (
        defaults.retained_earnings_account_id if defaults else None
    )
    if retained_id is None:
        raise ValidationError(
            "Configure retained_earnings_account_id (e.g. 341) before closing fiscal year."
        )
    if await session.get(Account, retained_id) is None:
        raise NotFoundError("Retained earnings account not found.")

    # Aggregate revenue & expense accounts in company functional (base) currency
    pnl_q = (
        select(
            Account.id,
            Account.code,
            Account.name,
            Account.account_type,
            func.coalesce(func.sum(JournalLine.base_debit), 0),
            func.coalesce(func.sum(JournalLine.base_credit), 0),
        )
        .join(
            JournalLine,
            (JournalLine.tenant_id == Account.tenant_id) & (JournalLine.account_id == Account.id),
        )
        .join(
            JournalEntry,
            (JournalEntry.tenant_id == JournalLine.tenant_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            Account.company_id == data.company_id,
            Account.account_type.in_(("revenue", "expense")),
            JournalEntry.status == "posted",
            JournalEntry.entry_date >= data.date_from,
            JournalEntry.entry_date <= data.date_to,
        )
        .group_by(Account.id, Account.code, Account.name, Account.account_type)
        .order_by(Account.code.asc())
    )
    rows = (await session.execute(pnl_q)).all()

    closing_lines: list[tuple[UUID, str, Decimal, Decimal]] = []
    net_profit = ZERO
    for acct_id, code, name, _atype, raw_dr, raw_cr in rows:
        b_dr = quantize_currency(Decimal(str(raw_dr)), company.currency)
        b_cr = quantize_currency(Decimal(str(raw_cr)), company.currency)
        net = quantize_currency(b_cr - b_dr, company.currency)  # >0 = credit balance (profit)
        if net == ZERO:
            continue
        if net > ZERO:
            # Close credit balance (e.g., revenue) by debiting it
            closing_lines.append((acct_id, f"Year-end close {code} {name}", net, ZERO))
            net_profit = quantize_currency(net_profit + net, company.currency)
        else:
            # Close debit balance (e.g., expense) by crediting it
            abs_n = abs(net).quantize(MONEY_SCALE)
            closing_lines.append((acct_id, f"Year-end close {code} {name}", ZERO, abs_n))
            net_profit = quantize_currency(net_profit - abs_n, company.currency)

    if not closing_lines:
        raise ConflictError("No posted revenue or expense balances found to close for this range.")

    summary_id = data.income_summary_account_id or (
        defaults.income_summary_account_id if defaults else None
    )
    if net_profit > ZERO:
        if summary_id is not None:
            closing_lines.append(
                (summary_id, "Transfer P&L to Income Summary (801)", ZERO, net_profit)
            )
            closing_lines.append(
                (summary_id, "Close Income Summary (801) to Retained Earnings", net_profit, ZERO)
            )
        closing_lines.append(
            (retained_id, "Net Profit transferred to Retained Earnings", ZERO, net_profit)
        )
    elif net_profit < ZERO:
        loss = abs(net_profit).quantize(MONEY_SCALE)
        if summary_id is not None:
            closing_lines.append((summary_id, "Transfer P&L to Income Summary (801)", loss, ZERO))
            closing_lines.append(
                (summary_id, "Close Income Summary (801) to Retained Earnings", ZERO, loss)
            )
        closing_lines.append((retained_id, "Net Loss transferred to Retained Earnings", loss, ZERO))

    tot_dr = quantize_currency(sum((dr for _, _, dr, _ in closing_lines), ZERO), company.currency)
    tot_cr = quantize_currency(sum((cr for _, _, _, cr in closing_lines), ZERO), company.currency)
    cdate = data.closing_date or data.date_to

    entry = JournalEntry(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        journal_id=data.journal_id,
        entry_date=cdate,
        reference=f"FY-CLOSE-{data.date_to.year}",
        memo=data.memo
        or f"Fiscal Year Close ({data.date_from.isoformat()}..{data.date_to.isoformat()})",
        currency=company.currency,
        fx_rate=ONE,
        base_currency=company.currency,
        status="draft",
        total_debit=tot_dr,
        total_credit=tot_cr,
        total_base_debit=tot_dr,
        total_base_credit=tot_cr,
        created_by=actor.user_id,
    )
    session.add(entry)
    await session.flush()

    lines: list[JournalLine] = []
    for idx, (acct_id, desc, dr, cr) in enumerate(closing_lines, start=1):
        jl = JournalLine(
            tenant_id=actor.tenant_id,
            entry_id=entry.id,
            line_no=idx,
            account_id=acct_id,
            description=desc,
            debit=dr,
            credit=cr,
            base_debit=dr,
            base_credit=cr,
        )
        session.add(jl)
        lines.append(jl)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.fiscal_year.closing_drafted",
        resource_type="journal_entry",
        resource_id=entry.id,
        payload={
            "date_from": data.date_from.isoformat(),
            "date_to": data.date_to.isoformat(),
            "net_profit": format(net_profit, "f"),
        },
    )
    await session.commit()
    return entry, lines
