"""Optional connectors: seed CoA from country packs & create Accounting drafts."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import field_serializer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.db import get_db
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput, StrictOutput
from corebase.localization.registry import get_country_pack
from corebase.modules.accounting import service as acct_service
from corebase.modules.accounting.models import Account
from corebase.modules.accounting.router import _entry_out
from corebase.modules.accounting.schemas import (
    AccountOut,
    JournalEntryCreate,
    JournalEntryOut,
    JournalLineInput,
)
from corebase.modules.invoicing import service as inv_service
from corebase.modules.invoicing.models import Invoice
from corebase.modules.purchase import service as purchase_service
from corebase.modules.purchase.models import PurchaseBill


class VatSummaryRow(StrictOutput):
    currency: str
    output_vat: Decimal
    input_vat: Decimal
    net_vat_payable: Decimal
    sales_taxable_base: Decimal
    purchase_taxable_base: Decimal

    @field_serializer(
        "output_vat",
        "input_vat",
        "net_vat_payable",
        "sales_taxable_base",
        "purchase_taxable_base",
    )
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class SimplifiedTaxSummaryRow(StrictOutput):
    currency: str
    invoice_count: int
    gross_turnover: Decimal
    tax_rate_percent: Decimal
    simplified_tax_payable: Decimal

    @field_serializer("gross_turnover", "tax_rate_percent", "simplified_tax_payable")
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class InvoiceDraftMapping(StrictInput):
    journal_id: UUID
    ar_account_id: UUID
    revenue_account_id: UUID
    tax_account_id: UUID | None = None


class BillDraftMapping(StrictInput):
    journal_id: UUID
    ap_account_id: UUID
    expense_account_id: UUID
    tax_account_id: UUID | None = None


accounting_localization_router = APIRouter(prefix="/api/v1/accounting", tags=["connectors"])
invoicing_accounting_router = APIRouter(prefix="/api/v1/invoicing", tags=["connectors"])
purchase_accounting_router = APIRouter(prefix="/api/v1/purchase", tags=["connectors"])


@accounting_localization_router.post(
    "/companies/{company_id}/seed-coa",
    response_model=list[AccountOut],
    status_code=status.HTTP_201_CREATED,
)
async def seed_company_coa_from_localization(
    company_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[AccountOut]:
    await PolicyService.require(session, actor, "accounting.setup.write", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    pack = get_country_pack(company.country_code)
    existing_codes = set(
        (await session.scalars(select(Account.code).where(Account.company_id == company_id))).all()
    )

    created: list[Account] = []
    for tpl in pack.coa_template():
        if tpl.code in existing_codes:
            continue
        acct = Account(
            tenant_id=actor.tenant_id,
            company_id=company_id,
            code=tpl.code,
            name=tpl.name,
            account_type=tpl.account_type,
            currency=company.currency,
        )
        session.add(acct)
        created.append(acct)

    if created:
        await session.flush()
        AuditService.record(
            session,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="accounting.coa.seeded",
            resource_type="company",
            resource_id=company_id,
            payload={"country_code": company.country_code, "created_count": len(created)},
        )

    all_accts = list(
        (
            await session.scalars(
                select(Account).where(Account.company_id == company_id).order_by(Account.code.asc())
            )
        ).all()
    )
    if created:
        await session.commit()
    return [AccountOut.model_validate(a) for a in all_accts]


@invoicing_accounting_router.post(
    "/invoices/{invoice_id}/create-journal-draft",
    response_model=JournalEntryOut,
    status_code=status.HTTP_201_CREATED,
)
async def invoice_to_journal_draft(
    invoice_id: UUID,
    body: InvoiceDraftMapping,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    inv, _, _ = await inv_service.get_invoice(session, actor, invoice_id)
    if inv.status not in ("issued", "partially_paid", "paid"):
        raise ConflictError("Only issued or paid invoices can generate accounting drafts.")
    if inv.grand_total <= Decimal("0"):
        raise ConflictError("Cannot create a zero-value journal entry.")

    is_credit_note = inv.doc_type == "credit_note"
    if is_credit_note:
        # Credit note reverses revenue & output VAT (Debit Revenue + VAT, Credit AR)
        lines = [
            JournalLineInput(
                account_id=body.revenue_account_id,
                description=f"Revenue reversal for {inv.invoice_number}",
                debit=format(inv.subtotal, "f"),
                credit="0",
            ),
            JournalLineInput(
                account_id=body.ar_account_id,
                description=f"AR credit for {inv.invoice_number}",
                debit="0",
                credit=format(inv.grand_total, "f"),
            ),
        ]
        if inv.tax_total > Decimal("0"):
            if body.tax_account_id is None:
                raise ConflictError("tax_account_id is required when the credit note includes tax.")
            lines.append(
                JournalLineInput(
                    account_id=body.tax_account_id,
                    description=f"Output tax reversal for {inv.invoice_number}",
                    debit=format(inv.tax_total, "f"),
                    credit="0",
                )
            )
    else:
        lines = [
            JournalLineInput(
                account_id=body.ar_account_id,
                description=f"AR for {inv.invoice_number}",
                debit=format(inv.grand_total, "f"),
                credit="0",
            ),
            JournalLineInput(
                account_id=body.revenue_account_id,
                description=f"Revenue for {inv.invoice_number}",
                debit="0",
                credit=format(inv.subtotal, "f"),
            ),
        ]
        if inv.tax_total > Decimal("0"):
            if body.tax_account_id is None:
                raise ConflictError("tax_account_id is required when the invoice includes tax.")
            lines.append(
                JournalLineInput(
                    account_id=body.tax_account_id,
                    description=f"Output tax for {inv.invoice_number}",
                    debit="0",
                    credit=format(inv.tax_total, "f"),
                )
            )

    entry_in = JournalEntryCreate(
        company_id=inv.company_id,
        journal_id=body.journal_id,
        entry_date=inv.issue_date or datetime.now(UTC).date(),
        reference=inv.invoice_number,
        memo=f"Draft from invoice {inv.invoice_number}",
        currency=inv.currency,
        lines=lines,
        idempotency_key=f"inv-je:{inv.id}",
    )
    entry, entry_lines = await acct_service.create_draft_entry(session, actor, entry_in)
    return _entry_out(entry, entry_lines)


@purchase_accounting_router.post(
    "/bills/{bill_id}/create-journal-draft",
    response_model=JournalEntryOut,
    status_code=status.HTTP_201_CREATED,
)
async def bill_to_journal_draft(
    bill_id: UUID,
    body: BillDraftMapping,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    match, _, _ = await purchase_service.get_bill(session, actor, bill_id)
    if match.status not in ("posted", "partially_paid", "paid"):
        raise ConflictError("Only posted or paid vendor bills can generate accounting drafts.")

    lines: list[JournalLineInput] = [
        JournalLineInput(
            account_id=body.expense_account_id,
            description=f"Expense for {match.bill_number}",
            debit=format(match.subtotal, "f"),
            credit="0",
        ),
        JournalLineInput(
            account_id=body.ap_account_id,
            description=f"AP for {match.bill_number}",
            debit="0",
            credit=format(match.grand_total, "f"),
        ),
    ]
    if match.tax_total > Decimal("0"):
        if body.tax_account_id is None:
            raise ConflictError("tax_account_id is required when the bill includes tax.")
        lines.append(
            JournalLineInput(
                account_id=body.tax_account_id,
                description=f"Input tax for {match.bill_number}",
                debit=format(match.tax_total, "f"),
                credit="0",
            )
        )

    entry_in = JournalEntryCreate(
        company_id=match.company_id,
        journal_id=body.journal_id,
        entry_date=match.bill_date or datetime.now(UTC).date(),
        reference=match.bill_number,
        memo=f"Draft from vendor bill {match.bill_number}",
        currency=match.currency,
        lines=lines,
        idempotency_key=f"bill-je:{match.id}",
    )
    entry, entry_lines = await acct_service.create_draft_entry(session, actor, entry_in)
    return _entry_out(entry, entry_lines)


@accounting_localization_router.get("/vat-summary", response_model=list[VatSummaryRow])
async def company_vat_summary(
    company_id: UUID,
    start_date: date,
    end_date: date,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[VatSummaryRow]:
    """Compute Output ƏDV (Invoices) vs Input ƏDV (Vendor Bills) for a date range."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    zero = Decimal("0").quantize(MONEY_SCALE)

    can_invoicing = await PolicyService.can(
        session, actor, "invoicing.invoice.read", company_id=company_id
    )
    can_purchase = await PolicyService.can(
        session, actor, "purchase.bill.read", company_id=company_id
    )

    # Output VAT from issued/paid Invoices (only when invoicing is enabled & permitted)
    invoices = (
        (
            await session.scalars(
                select(Invoice).where(
                    Invoice.company_id == company_id,
                    Invoice.status.in_(("issued", "partially_paid", "paid")),
                    Invoice.issue_date >= start_date,
                    Invoice.issue_date <= end_date,
                )
            )
        ).all()
        if can_invoicing
        else []
    )

    bills = (
        (
            await session.scalars(
                select(PurchaseBill).where(
                    PurchaseBill.company_id == company_id,
                    PurchaseBill.status.in_(("posted", "partially_paid", "paid")),
                    PurchaseBill.bill_date >= start_date,
                    PurchaseBill.bill_date <= end_date,
                )
            )
        ).all()
        if can_purchase
        else []
    )

    buckets: dict[str, list[Decimal]] = {}
    for inv in invoices:
        sign = Decimal("-1") if inv.doc_type == "credit_note" else Decimal("1")
        row = buckets.setdefault(inv.currency, [zero, zero, zero, zero])
        row[0] += inv.tax_total * sign
        row[2] += inv.subtotal * sign

    for bill in bills:
        row = buckets.setdefault(bill.currency, [zero, zero, zero, zero])
        row[1] += bill.tax_total
        row[3] += bill.subtotal

    out: list[VatSummaryRow] = []
    for cur in sorted(buckets):
        out_vat, in_vat, s_base, p_base = buckets[cur]
        out.append(
            VatSummaryRow(
                currency=cur,
                output_vat=out_vat.quantize(MONEY_SCALE),
                input_vat=in_vat.quantize(MONEY_SCALE),
                net_vat_payable=(out_vat - in_vat).quantize(MONEY_SCALE),
                sales_taxable_base=s_base.quantize(MONEY_SCALE),
                purchase_taxable_base=p_base.quantize(MONEY_SCALE),
            )
        )
    return out


@accounting_localization_router.get(
    "/simplified-tax-summary", response_model=list[SimplifiedTaxSummaryRow]
)
async def company_simplified_tax_summary(
    company_id: UUID,
    start_date: date,
    end_date: date,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[SimplifiedTaxSummaryRow]:
    """Compute Azerbaijan Simplified Tax (Sadələşdirilmiş vergi 2%) on issued turnover."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    pack = get_country_pack(company.country_code)
    rate_percent = next(
        (r.rate_percent for r in pack.tax_rules(end_date) if r.code == "AZ_SIMPLIFIED_2"),
        Decimal("2.000000"),
    )
    rate_ratio = rate_percent / Decimal("100")
    zero = Decimal("0").quantize(MONEY_SCALE)

    can_invoicing = await PolicyService.can(
        session, actor, "invoicing.invoice.read", company_id=company_id
    )
    invoices = (
        (
            await session.scalars(
                select(Invoice).where(
                    Invoice.company_id == company_id,
                    Invoice.status.in_(("issued", "partially_paid", "paid")),
                    Invoice.issue_date >= start_date,
                    Invoice.issue_date <= end_date,
                )
            )
        ).all()
        if can_invoicing
        else []
    )

    turnover: dict[str, Decimal] = {}
    counts: dict[str, int] = {}
    for inv in invoices:
        sign = Decimal("-1") if inv.doc_type == "credit_note" else Decimal("1")
        turnover[inv.currency] = turnover.get(inv.currency, zero) + inv.subtotal * sign
        counts[inv.currency] = counts.get(inv.currency, 0) + 1

    out: list[SimplifiedTaxSummaryRow] = []
    for cur in sorted(turnover):
        gross = turnover[cur].quantize(MONEY_SCALE)
        taxable = max(gross, zero)
        payable = (taxable * rate_ratio).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
        out.append(
            SimplifiedTaxSummaryRow(
                currency=cur,
                invoice_count=counts[cur],
                gross_turnover=gross,
                tax_rate_percent=rate_percent.quantize(MONEY_SCALE),
                simplified_tax_payable=payable,
            )
        )
    return out
