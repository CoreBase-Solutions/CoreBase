"""Automatic Subledger -> General Ledger Posting Engine (Faza 1 §4.1 & IAS 21 FX).

Registered via ``corebase.core.hooks`` in ``app/main.py`` so modules remain 100%
independent while automatically producing balanced GL entries (draft or posted)
inside the exact same database transaction when ``CompanyAccountingDefaults`` has
``auto_post_enabled = True``.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.hooks import register_hook
from corebase.core.models import Company, TenantModule
from corebase.core.money import MONEY_SCALE, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor
from corebase.modules.accounting.closing_service import resolve_fx_rate
from corebase.modules.accounting.models import (
    Account,
    CompanyAccountingDefaults,
    FiscalPeriod,
    JournalEntry,
    JournalLine,
)

logger = logging.getLogger("corebase.connectors.auto_gl")

ZERO = Decimal("0").quantize(MONEY_SCALE)
ONE = Decimal("1").quantize(MONEY_SCALE)


async def _load_active_defaults(
    session: AsyncSession, company_id: UUID
) -> tuple[Company, CompanyAccountingDefaults] | None:
    acct_mod = await session.scalar(
        select(TenantModule).where(
            TenantModule.module_key == "accounting",
            TenantModule.is_enabled.is_(True),
        )
    )
    if acct_mod is None:
        return None
    defaults = await session.scalar(
        select(CompanyAccountingDefaults).where(
            CompanyAccountingDefaults.company_id == company_id,
            CompanyAccountingDefaults.auto_post_enabled.is_(True),
        )
    )
    if defaults is None or defaults.default_journal_id is None:
        return None
    company = await session.get(Company, company_id)
    if company is None:
        return None
    return company, defaults


async def _create_gl_entry(
    session: AsyncSession,
    actor: Actor,
    *,
    company: Company,
    defaults: CompanyAccountingDefaults,
    entry_date: date,
    reference: str | None,
    memo: str,
    currency: str,
    fx_rate: Decimal,
    idempotency_key: str,
    lines_spec: Sequence[tuple[UUID, UUID | None, str, Decimal, Decimal]],
) -> JournalEntry | None:
    """Insert a balanced auto-GL JournalEntry in the caller's open transaction."""
    if defaults.default_journal_id is None or len(lines_spec) < 2:
        return None
    existing = await session.scalar(
        select(JournalEntry).where(JournalEntry.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    tot_dr = ZERO
    tot_cr = ZERO
    tot_b_dr = ZERO
    tot_b_cr = ZERO
    built: list[tuple[UUID, UUID | None, str, Decimal, Decimal, Decimal, Decimal]] = []
    last_dr = -1
    last_cr = -1
    for acct_id, party_id, desc, dr, cr in lines_spec:
        q_dr = quantize_currency(dr, currency) if dr > ZERO else ZERO
        q_cr = quantize_currency(cr, currency) if cr > ZERO else ZERO
        if q_dr == ZERO and q_cr == ZERO:
            continue
        b_dr = quantize_currency(q_dr * fx_rate, company.currency) if q_dr > ZERO else ZERO
        b_cr = quantize_currency(q_cr * fx_rate, company.currency) if q_cr > ZERO else ZERO
        if q_dr > ZERO:
            last_dr = len(built)
        if q_cr > ZERO:
            last_cr = len(built)
        tot_dr = quantize_currency(tot_dr + q_dr, currency)
        tot_cr = quantize_currency(tot_cr + q_cr, currency)
        tot_b_dr = quantize_currency(tot_b_dr + b_dr, company.currency)
        tot_b_cr = quantize_currency(tot_b_cr + b_cr, company.currency)
        built.append((acct_id, party_id, desc, q_dr, q_cr, b_dr, b_cr))

    if len(built) < 2 or tot_dr <= ZERO or tot_dr != tot_cr:
        return None

    base_diff = quantize_currency(tot_b_dr - tot_b_cr, company.currency)
    if base_diff != ZERO:
        if base_diff > ZERO and last_cr >= 0:
            a, p, d, dr, cr, b_dr, b_cr = built[last_cr]
            built[last_cr] = (
                a,
                p,
                d,
                dr,
                cr,
                b_dr,
                quantize_currency(b_cr + base_diff, company.currency),
            )
            tot_b_cr = quantize_currency(tot_b_cr + base_diff, company.currency)
        elif base_diff < ZERO and last_dr >= 0:
            adj = abs(base_diff).quantize(MONEY_SCALE)
            a, p, d, dr, cr, b_dr, b_cr = built[last_dr]
            built[last_dr] = (
                a,
                p,
                d,
                dr,
                cr,
                quantize_currency(b_dr + adj, company.currency),
                b_cr,
            )
            tot_b_dr = quantize_currency(tot_b_dr + adj, company.currency)

    entry = JournalEntry(
        tenant_id=actor.tenant_id,
        company_id=company.id,
        journal_id=defaults.default_journal_id,
        entry_date=entry_date,
        reference=reference,
        memo=memo,
        currency=currency,
        fx_rate=fx_rate,
        base_currency=company.currency,
        status="draft",
        total_debit=tot_dr,
        total_credit=tot_cr,
        total_base_debit=tot_b_dr,
        total_base_credit=tot_b_cr,
        created_by=actor.user_id,
        idempotency_key=idempotency_key,
    )
    session.add(entry)
    await session.flush()

    for line_no, (acct_id, party_id, desc, dr, cr, b_dr, b_cr) in enumerate(built, start=1):
        session.add(
            JournalLine(
                tenant_id=actor.tenant_id,
                entry_id=entry.id,
                line_no=line_no,
                account_id=acct_id,
                party_id=party_id,
                description=desc,
                debit=dr,
                credit=cr,
                base_debit=b_dr,
                base_credit=b_cr,
            )
        )
    await session.flush()

    # Auto-post immediately only if company permits auto-posting (four-eyes off & open period)
    if defaults.auto_post_mode == "posted" and not company.require_four_eyes:
        open_period = await session.scalar(
            select(FiscalPeriod.id).where(
                FiscalPeriod.company_id == company.id,
                FiscalPeriod.start_date <= entry_date,
                FiscalPeriod.end_date >= entry_date,
                FiscalPeriod.status == "open",
            )
        )
        if open_period is not None:
            entry.entry_number = await allocate_number(
                session, tenant_id=actor.tenant_id, company_id=company.id, doc_type="JE"
            )
            entry.status = "posted"
            entry.posted_by = actor.user_id
            entry.posted_at = datetime.now(UTC)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="accounting.auto_gl.created",
        resource_type="journal_entry",
        resource_id=entry.id,
        payload={
            "reference": reference,
            "status": entry.status,
            "total_base_debit": format(tot_b_dr, "f"),
        },
    )
    return entry


async def _on_invoice_issued(session: AsyncSession, actor: Actor, payload: dict[str, Any]) -> None:
    company_id: UUID = payload["company_id"]
    loaded = await _load_active_defaults(session, company_id)
    if loaded is None:
        return
    company, defaults = loaded
    if defaults.ar_account_id is None or defaults.revenue_account_id is None:
        return

    grand: Decimal = payload["grand_total"]
    sub: Decimal = payload["subtotal"]
    tax: Decimal = payload["tax_total"]
    if grand <= ZERO:
        return
    if tax > ZERO and defaults.output_vat_account_id is None:
        return

    inv_date: date = payload.get("issue_date") or datetime.now(UTC).date()
    currency: str = payload["currency"]
    fx_rate = await resolve_fx_rate(
        session, currency=currency, base_currency=company.currency, on_date=inv_date
    )
    if fx_rate is None:
        logger.warning(
            "Skipping auto-GL for invoice %s: missing FX rate for %s/%s on %s",
            payload["invoice_id"],
            currency,
            company.currency,
            inv_date,
        )
        return

    party_id: UUID = payload["party_id"]
    inv_num: str | None = payload.get("invoice_number")
    is_cn = payload.get("doc_type") == "credit_note"

    lines: list[tuple[UUID, UUID | None, str, Decimal, Decimal]] = []
    if is_cn:
        if sub > ZERO:
            lines.append(
                (defaults.revenue_account_id, None, f"Revenue reversal {inv_num}", sub, ZERO)
            )
        if tax > ZERO and defaults.output_vat_account_id is not None:
            lines.append(
                (defaults.output_vat_account_id, None, f"Output VAT reversal {inv_num}", tax, ZERO)
            )
        lines.append((defaults.ar_account_id, party_id, f"AR credit {inv_num}", ZERO, grand))
    else:
        lines.append((defaults.ar_account_id, party_id, f"AR {inv_num}", grand, ZERO))
        if sub > ZERO:
            lines.append((defaults.revenue_account_id, None, f"Revenue {inv_num}", ZERO, sub))
        if tax > ZERO and defaults.output_vat_account_id is not None:
            lines.append((defaults.output_vat_account_id, None, f"Output VAT {inv_num}", ZERO, tax))

    await _create_gl_entry(
        session,
        actor,
        company=company,
        defaults=defaults,
        entry_date=inv_date,
        reference=inv_num,
        memo=f"Auto-GL: {'Credit Note' if is_cn else 'Invoice'} {inv_num}",
        currency=currency,
        fx_rate=fx_rate,
        idempotency_key=f"autogl:invoice:{payload['invoice_id']}",
        lines_spec=lines,
    )


async def _on_invoice_payment(session: AsyncSession, actor: Actor, payload: dict[str, Any]) -> None:
    company_id: UUID = payload["company_id"]
    loaded = await _load_active_defaults(session, company_id)
    if loaded is None:
        return
    company, defaults = loaded
    cash_or_bank = (
        (defaults.cash_account_id if payload.get("method") == "cash" else defaults.bank_account_id)
        or defaults.bank_account_id
        or defaults.cash_account_id
    )
    if defaults.ar_account_id is None or cash_or_bank is None:
        return

    amount: Decimal = payload["amount"]
    currency: str = payload["currency"]
    pay_date: date = payload["payment_date"]
    inv_date: date = payload.get("invoice_issue_date") or pay_date
    party_id: UUID = payload["party_id"]
    inv_num: str | None = payload.get("invoice_number")

    pay_rate = await resolve_fx_rate(
        session, currency=currency, base_currency=company.currency, on_date=pay_date
    )
    inv_rate = await resolve_fx_rate(
        session, currency=currency, base_currency=company.currency, on_date=inv_date
    )
    if pay_rate is None or inv_rate is None:
        return

    # IAS 21 Realized FX Gain/Loss when foreign currency payment rate differs from invoice rate
    if (
        currency != company.currency
        and pay_rate != inv_rate
        and defaults.fx_gain_account_id is not None
        and defaults.fx_loss_account_id is not None
    ):
        pay_base = quantize_currency(amount * pay_rate, company.currency)
        ar_base = quantize_currency(amount * inv_rate, company.currency)
        diff = quantize_currency(pay_base - ar_base, company.currency)
        lines: list[tuple[UUID, UUID | None, str, Decimal, Decimal]] = [
            (
                cash_or_bank,
                None,
                f"Payment received {inv_num} ({currency} @ {pay_rate})",
                pay_base,
                ZERO,
            ),
            (
                defaults.ar_account_id,
                party_id,
                f"AR settlement {inv_num} ({currency} @ {inv_rate})",
                ZERO,
                ar_base,
            ),
        ]
        if diff > ZERO:
            lines.append(
                (defaults.fx_gain_account_id, None, f"Realized FX Gain {inv_num}", ZERO, diff)
            )
        elif diff < ZERO:
            lines.append(
                (defaults.fx_loss_account_id, None, f"Realized FX Loss {inv_num}", abs(diff), ZERO)
            )
        await _create_gl_entry(
            session,
            actor,
            company=company,
            defaults=defaults,
            entry_date=pay_date,
            reference=inv_num,
            memo=f"Auto-GL: Customer payment & realized FX for {inv_num}",
            currency=company.currency,
            fx_rate=ONE,
            idempotency_key=f"autogl:invpay:{payload['payment_id']}",
            lines_spec=lines,
        )
        return

    await _create_gl_entry(
        session,
        actor,
        company=company,
        defaults=defaults,
        entry_date=pay_date,
        reference=inv_num,
        memo=f"Auto-GL: Customer payment for {inv_num}",
        currency=currency,
        fx_rate=pay_rate,
        idempotency_key=f"autogl:invpay:{payload['payment_id']}",
        lines_spec=[
            (cash_or_bank, None, f"Payment received {inv_num}", amount, ZERO),
            (defaults.ar_account_id, party_id, f"AR settlement {inv_num}", ZERO, amount),
        ],
    )


async def _on_bill_posted(session: AsyncSession, actor: Actor, payload: dict[str, Any]) -> None:
    company_id: UUID = payload["company_id"]
    loaded = await _load_active_defaults(session, company_id)
    if loaded is None:
        return
    company, defaults = loaded
    dr_acct = defaults.expense_account_id or defaults.inventory_account_id
    if defaults.ap_account_id is None or dr_acct is None:
        return

    grand: Decimal = payload["grand_total"]
    sub: Decimal = payload["subtotal"]
    tax: Decimal = payload["tax_total"]
    if grand <= ZERO:
        return
    if tax > ZERO and defaults.input_vat_account_id is None:
        return

    bill_date: date = payload.get("bill_date") or datetime.now(UTC).date()
    currency: str = payload["currency"]
    fx_rate = await resolve_fx_rate(
        session, currency=currency, base_currency=company.currency, on_date=bill_date
    )
    if fx_rate is None:
        return

    party_id: UUID = payload["party_id"]
    bill_num: str | None = payload.get("bill_number")
    lines: list[tuple[UUID, UUID | None, str, Decimal, Decimal]] = []
    if sub > ZERO:
        lines.append((dr_acct, None, f"Purchase expense {bill_num}", sub, ZERO))
    if tax > ZERO and defaults.input_vat_account_id is not None:
        lines.append((defaults.input_vat_account_id, None, f"Input VAT {bill_num}", tax, ZERO))
    lines.append((defaults.ap_account_id, party_id, f"AP {bill_num}", ZERO, grand))

    await _create_gl_entry(
        session,
        actor,
        company=company,
        defaults=defaults,
        entry_date=bill_date,
        reference=bill_num,
        memo=f"Auto-GL: Vendor Bill {bill_num}",
        currency=currency,
        fx_rate=fx_rate,
        idempotency_key=f"autogl:bill:{payload['bill_id']}",
        lines_spec=lines,
    )


async def _on_bill_payment(session: AsyncSession, actor: Actor, payload: dict[str, Any]) -> None:
    company_id: UUID = payload["company_id"]
    loaded = await _load_active_defaults(session, company_id)
    if loaded is None:
        return
    company, defaults = loaded
    cash_or_bank = (
        (defaults.cash_account_id if payload.get("method") == "cash" else defaults.bank_account_id)
        or defaults.bank_account_id
        or defaults.cash_account_id
    )
    if defaults.ap_account_id is None or cash_or_bank is None:
        return

    amount: Decimal = payload["amount"]
    currency: str = payload["currency"]
    pay_date: date = payload["payment_date"]
    bill_date: date = payload.get("bill_date") or pay_date
    party_id: UUID = payload["party_id"]
    bill_num: str | None = payload.get("bill_number")

    pay_rate = await resolve_fx_rate(
        session, currency=currency, base_currency=company.currency, on_date=pay_date
    )
    bill_rate = await resolve_fx_rate(
        session, currency=currency, base_currency=company.currency, on_date=bill_date
    )
    if pay_rate is None or bill_rate is None:
        return

    if (
        currency != company.currency
        and pay_rate != bill_rate
        and defaults.fx_gain_account_id is not None
        and defaults.fx_loss_account_id is not None
    ):
        pay_base = quantize_currency(amount * pay_rate, company.currency)
        ap_base = quantize_currency(amount * bill_rate, company.currency)
        diff = quantize_currency(ap_base - pay_base, company.currency)  # >0 = paid less AZN -> gain
        lines: list[tuple[UUID, UUID | None, str, Decimal, Decimal]] = [
            (defaults.ap_account_id, party_id, f"AP settlement {bill_num}", ap_base, ZERO),
            (cash_or_bank, None, f"Supplier payment {bill_num}", ZERO, pay_base),
        ]
        if diff > ZERO:
            lines.append(
                (defaults.fx_gain_account_id, None, f"Realized FX Gain {bill_num}", ZERO, diff)
            )
        elif diff < ZERO:
            lines.append(
                (defaults.fx_loss_account_id, None, f"Realized FX Loss {bill_num}", abs(diff), ZERO)
            )
        await _create_gl_entry(
            session,
            actor,
            company=company,
            defaults=defaults,
            entry_date=pay_date,
            reference=bill_num,
            memo=f"Auto-GL: Supplier payment & realized FX for {bill_num}",
            currency=company.currency,
            fx_rate=ONE,
            idempotency_key=f"autogl:billpay:{payload['payment_id']}",
            lines_spec=lines,
        )
        return

    await _create_gl_entry(
        session,
        actor,
        company=company,
        defaults=defaults,
        entry_date=pay_date,
        reference=bill_num,
        memo=f"Auto-GL: Supplier payment for {bill_num}",
        currency=currency,
        fx_rate=pay_rate,
        idempotency_key=f"autogl:billpay:{payload['payment_id']}",
        lines_spec=[
            (defaults.ap_account_id, party_id, f"AP settlement {bill_num}", amount, ZERO),
            (cash_or_bank, None, f"Supplier payment {bill_num}", ZERO, amount),
        ],
    )


async def _on_stock_moved(session: AsyncSession, actor: Actor, payload: dict[str, Any]) -> None:
    company_id: UUID = payload["company_id"]
    total_cost: Decimal = payload["total_cost"]
    if total_cost <= ZERO:
        return
    loaded = await _load_active_defaults(session, company_id)
    if loaded is None:
        return
    company, defaults = loaded
    doc_type: str = payload["doc_type"]
    doc_num: str = payload["doc_number"]
    move_date: date = payload["move_date"]
    currency: str = payload["currency"]

    if doc_type == "shipment":
        if defaults.cogs_account_id is None or defaults.inventory_account_id is None:
            return
        lines = [
            (defaults.cogs_account_id, None, f"COGS for {doc_num}", total_cost, ZERO),
            (defaults.inventory_account_id, None, f"Inventory out {doc_num}", ZERO, total_cost),
        ]
        memo = f"Auto-GL: COGS for stock shipment {doc_num}"
    elif doc_type == "receipt":
        if defaults.inventory_account_id is None or defaults.ap_account_id is None:
            return
        lines = [
            (defaults.inventory_account_id, None, f"Inventory receipt {doc_num}", total_cost, ZERO),
            (defaults.ap_account_id, None, f"GRNI / AP accrual {doc_num}", ZERO, total_cost),
        ]
        memo = f"Auto-GL: Inventory receipt {doc_num}"
    else:
        return

    await _create_gl_entry(
        session,
        actor,
        company=company,
        defaults=defaults,
        entry_date=move_date,
        reference=doc_num,
        memo=memo,
        currency=currency,
        fx_rate=ONE,
        idempotency_key=f"autogl:stock:{payload['document_id']}",
        lines_spec=lines,
    )


async def _on_payroll_approved(
    session: AsyncSession, actor: Actor, payload: dict[str, Any]
) -> None:
    """Auto-GL for approved Payroll Run: Dr 721 Expense -> Cr 533 Salary, 521 Tax, 522 Social."""
    company_id: UUID = payload["company_id"]
    total_er_cost: Decimal = payload["total_employer_cost"]
    if total_er_cost <= ZERO:
        return
    loaded = await _load_active_defaults(session, company_id)
    if loaded is None:
        return
    company, defaults = loaded

    accts = {
        a.code: a.id
        for a in (
            await session.scalars(select(Account).where(Account.company_id == company_id))
        ).all()
    }
    exp_id = accts.get("721") or defaults.expense_account_id
    sal_id = accts.get("533") or defaults.ap_account_id
    tax_id = accts.get("521") or defaults.output_vat_account_id or sal_id
    soc_id = accts.get("522") or tax_id
    if exp_id is None or sal_id is None or tax_id is None or soc_id is None:
        return

    run_num: str = payload["run_number"]
    pay_date: date = payload["pay_date"]
    currency: str = payload["currency"]
    net_plus_other: Decimal = payload["total_net_plus_other"]
    inc_tax: Decimal = payload["total_income_tax"]
    social: Decimal = payload["total_social"]

    lines: list[tuple[UUID, UUID | None, str, Decimal, Decimal]] = [
        (exp_id, None, f"Payroll & social expense {run_num}", total_er_cost, ZERO),
    ]
    if net_plus_other > ZERO:
        lines.append((sal_id, None, f"Net salary payable {run_num}", ZERO, net_plus_other))
    if inc_tax > ZERO:
        lines.append((tax_id, None, f"Payroll income tax payable {run_num}", ZERO, inc_tax))
    if social > ZERO:
        lines.append((soc_id, None, f"DSMF/ITS/ISI payable {run_num}", ZERO, social))

    await _create_gl_entry(
        session,
        actor,
        company=company,
        defaults=defaults,
        entry_date=pay_date,
        reference=run_num,
        memo=f"Auto-GL: Payroll accrual {run_num}",
        currency=currency,
        fx_rate=ONE,
        idempotency_key=f"autogl:payroll:{payload['run_id']}",
        lines_spec=lines,
    )


async def _on_depreciation_posted(
    session: AsyncSession, actor: Actor, payload: dict[str, Any]
) -> None:
    """Auto-GL for Fixed Asset monthly depreciation: Dr 721 Expense -> Cr 112 Accum. Dep."""
    company_id: UUID = payload["company_id"]
    total_ifrs: Decimal = payload["total_ifrs"]
    if total_ifrs <= ZERO:
        return
    loaded = await _load_active_defaults(session, company_id)
    if loaded is None:
        return
    company, defaults = loaded
    accts = {
        a.code: a.id
        for a in (
            await session.scalars(select(Account).where(Account.company_id == company_id))
        ).all()
    }
    exp_id = accts.get("721") or defaults.expense_account_id
    accum_id = accts.get("112") or defaults.ap_account_id
    if exp_id is None or accum_id is None:
        return
    yr = int(payload["year"])
    mo = int(payload["month"])
    ref = f"DEP-{yr}-{mo:02d}"
    await _create_gl_entry(
        session,
        actor,
        company=company,
        defaults=defaults,
        entry_date=payload["entry_date"],
        reference=ref,
        memo=f"Auto-GL: Monthly Fixed Asset depreciation {yr}-{mo:02d}",
        currency=str(payload.get("currency") or company.currency),
        fx_rate=ONE,
        idempotency_key=f"autogl:dep:{company_id}:{yr}-{mo:02d}",
        lines_spec=[
            (exp_id, None, f"Depreciation expense {yr}-{mo:02d}", total_ifrs, ZERO),
            (accum_id, None, f"Accumulated depreciation {yr}-{mo:02d}", ZERO, total_ifrs),
        ],
    )


def register_auto_gl_hooks() -> None:
    """Register all subledger -> GL lifecycle hooks (idempotent)."""
    register_hook("invoicing.invoice.issued", _on_invoice_issued)
    register_hook("invoicing.payment.recorded", _on_invoice_payment)
    register_hook("purchase.bill.posted", _on_bill_posted)
    register_hook("purchase.payment.recorded", _on_bill_payment)
    register_hook("inventory.stock.moved", _on_stock_moved)
    register_hook("hr.payroll.approved", _on_payroll_approved)
    register_hook("assets.depreciation.posted", _on_depreciation_posted)
