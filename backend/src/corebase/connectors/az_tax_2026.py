"""Azerbaijan 2026 Tax Compliance, e-Qaimə XML Bridge & Multi-Sheet Tax Return Export."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from openpyxl import Workbook
from pydantic import Field, field_serializer, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.db import get_db
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.models import Company, Party
from corebase.core.money import (
    MONEY_SCALE,
    normalize_currency,
    parse_exact_decimal,
    quantize_currency,
)
from corebase.core.policy import Actor, PolicyService
from corebase.core.query import read_upload_limited
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput, StrictOutput
from corebase.localization.az.eqaime import EqaimeLineData, build_eqaime_xml, parse_eqaime_xml
from corebase.localization.az.tax_2026 import (
    calculate_profit_tax_2026,
    calculate_wht,
    evaluate_vat_threshold,
    validate_az_voen,
)
from corebase.modules.accounting.models import CbarRate
from corebase.modules.invoicing.models import Invoice, InvoiceLine
from corebase.modules.purchase import service as purchase_service
from corebase.modules.purchase.models import PurchaseBill, PurchasePayment
from corebase.modules.purchase.schemas import PurchaseLineInput, VendorBillCreate, VendorBillOut

az_tax_2026_router = APIRouter(prefix="/api/v1/localization/AZ", tags=["localization"])
az_eqaime_invoicing_router = APIRouter(prefix="/api/v1/invoicing", tags=["invoicing"])
az_eqaime_purchase_router = APIRouter(prefix="/api/v1/purchase", tags=["purchase"])

_MAX_XML_BYTES = 2 * 1024 * 1024


class VoenValidateIn(StrictInput):
    voen: str = Field(min_length=1, max_length=32)


class VoenValidateOut(StrictOutput):
    voen: str
    is_valid: bool
    voen_type: str | None
    message: str


class VatThresholdOut(StrictOutput):
    company_id: UUID
    as_of: date
    rolling_12m_standard_azn: Decimal
    rolling_12m_pos_cashless_azn: Decimal
    effective_turnover_azn: Decimal
    threshold_azn: Decimal
    percent_used: Decimal
    alert_level: str

    @field_serializer(
        "rolling_12m_standard_azn",
        "rolling_12m_pos_cashless_azn",
        "effective_turnover_azn",
        "threshold_azn",
        "percent_used",
    )
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class ProfitTaxIn(StrictInput):
    gross_revenue: str
    deductible_expenses: str
    non_deductible_expenses: str = "0"
    is_micro_enterprise: bool = False
    avg_employees: int = Field(default=0, ge=0, le=100_000)
    has_social_insurance_debt: bool = False

    @field_validator("gross_revenue", "deductible_expenses", "non_deductible_expenses")
    @classmethod
    def _v_num(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Amounts cannot be negative.")
        return format(dec, "f")


class ProfitTaxOut(StrictOutput):
    accounting_profit: Decimal
    non_deductible_expenses: Decimal
    taxable_profit: Decimal
    statutory_rate_percent: Decimal
    micro_relief_applied: bool
    relief_reason: str
    effective_rate_percent: Decimal
    tax_payable: Decimal

    @field_serializer(
        "accounting_profit",
        "non_deductible_expenses",
        "taxable_profit",
        "statutory_rate_percent",
        "effective_rate_percent",
        "tax_payable",
    )
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class WhtCalculateIn(StrictInput):
    gross_amount: str
    payment_kind: str
    currency: str = Field(default="AZN", min_length=3, max_length=3)

    @field_validator("gross_amount")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Gross amount must be positive.")
        return format(dec, "f")

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)


class WhtCalculateOut(StrictOutput):
    payment_kind: str
    currency: str
    gross_amount: Decimal
    rate_percent: Decimal
    wht_amount: Decimal
    net_payable: Decimal

    @field_serializer("gross_amount", "rate_percent", "wht_amount", "net_payable")
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class VatArt175SummaryOut(StrictOutput):
    company_id: UUID
    date_from: date
    date_to: date
    output_vat_azn: Decimal
    eligible_input_vat_azn: Decimal
    ineligible_input_vat_azn: Decimal
    net_vat_payable_azn: Decimal
    eligible_bill_count: int
    ineligible_bill_count: int

    @field_serializer(
        "output_vat_azn",
        "eligible_input_vat_azn",
        "ineligible_input_vat_azn",
        "net_vat_payable_azn",
    )
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


async def _fx_to_azn(session: AsyncSession, currency: str, on_date: date) -> Decimal:
    cur = currency.upper()
    if cur == "AZN":
        return Decimal("1")
    row = await session.scalar(
        select(CbarRate)
        .where(CbarRate.currency_code == cur, CbarRate.rate_date <= on_date)
        .order_by(CbarRate.rate_date.desc())
        .limit(1)
    )
    return row.rate_per_unit if row is not None else Decimal("1")


@az_tax_2026_router.post("/voen-validate", response_model=VoenValidateOut)
async def voen_validate(
    body: VoenValidateIn,
    _actor: Actor = Depends(get_current_actor),
) -> VoenValidateOut:
    ok, kind, msg = validate_az_voen(body.voen)
    return VoenValidateOut(voen=body.voen.strip(), is_valid=ok, voen_type=kind, message=msg)


@az_tax_2026_router.post("/profit-tax-calculate", response_model=ProfitTaxOut)
async def profit_tax_calculate(
    body: ProfitTaxIn,
    _actor: Actor = Depends(get_current_actor),
) -> ProfitTaxOut:
    res = calculate_profit_tax_2026(
        gross_revenue=parse_exact_decimal(body.gross_revenue),
        deductible_expenses=parse_exact_decimal(body.deductible_expenses),
        non_deductible_expenses=parse_exact_decimal(body.non_deductible_expenses),
        is_micro_enterprise=body.is_micro_enterprise,
        avg_employees=body.avg_employees,
        has_social_insurance_debt=body.has_social_insurance_debt,
    )
    return ProfitTaxOut(
        accounting_profit=res.accounting_profit,
        non_deductible_expenses=res.non_deductible_expenses,
        taxable_profit=res.taxable_profit,
        statutory_rate_percent=res.statutory_rate_percent,
        micro_relief_applied=res.micro_relief_applied,
        relief_reason=res.relief_reason,
        effective_rate_percent=res.effective_rate_percent,
        tax_payable=res.tax_payable,
    )


@az_tax_2026_router.post("/wht-calculate", response_model=WhtCalculateOut)
async def wht_calculate(
    body: WhtCalculateIn,
    _actor: Actor = Depends(get_current_actor),
) -> WhtCalculateOut:
    gross = parse_exact_decimal(body.gross_amount)
    try:
        rate, wht, net = calculate_wht(
            gross_amount=gross, payment_kind=body.payment_kind, currency=body.currency
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return WhtCalculateOut(
        payment_kind=body.payment_kind,
        currency=body.currency,
        gross_amount=quantize_currency(gross, body.currency),
        rate_percent=rate,
        wht_amount=wht,
        net_payable=net,
    )


@az_tax_2026_router.get("/vat-threshold", response_model=VatThresholdOut)
async def vat_threshold_monitor(
    company_id: UUID,
    as_of: date | None = None,
    pos_cashless_turnover_azn: str = "0",
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VatThresholdOut:
    """Compute rolling 12-month AZN taxable turnover vs 200,000 AZN VAT registration threshold."""
    await PolicyService.require(session, actor, "invoicing.invoice.read", company_id=company_id)
    ref_date = as_of or datetime.now(UTC).date()
    start_date = ref_date - timedelta(days=365)

    invoices = list(
        (
            await session.scalars(
                select(Invoice).where(
                    Invoice.company_id == company_id,
                    Invoice.status.in_(("issued", "partially_paid", "paid")),
                    Invoice.issue_date >= start_date,
                    Invoice.issue_date <= ref_date,
                )
            )
        ).all()
    )
    std_azn = Decimal("0")
    for inv in invoices:
        rate = await _fx_to_azn(session, inv.currency, inv.issue_date or ref_date)
        amt = quantize_currency(inv.subtotal * rate, "AZN")
        if inv.doc_type == "credit_note":
            std_azn -= amt
        else:
            std_azn += amt

    pos_azn = parse_exact_decimal(pos_cashless_turnover_azn)
    st = evaluate_vat_threshold(
        standard_turnover_azn=max(Decimal("0"), std_azn),
        pos_cashless_turnover_azn=max(Decimal("0"), pos_azn),
    )
    return VatThresholdOut(
        company_id=company_id,
        as_of=ref_date,
        rolling_12m_standard_azn=st.rolling_12m_standard_azn,
        rolling_12m_pos_cashless_azn=st.rolling_12m_pos_cashless_azn,
        effective_turnover_azn=st.effective_turnover_azn,
        threshold_azn=st.threshold_azn,
        percent_used=st.percent_used,
        alert_level=st.alert_level,
    )


@az_tax_2026_router.get("/vat-art175-summary", response_model=VatArt175SummaryOut)
async def vat_art175_summary(
    company_id: UUID,
    date_from: date,
    date_to: date,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VatArt175SummaryOut:
    """Strict AZ Art. 175 VAT summary (e-Qaimə + non-cash principal + VAT deposit)."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)

    invoices = list(
        (
            await session.scalars(
                select(Invoice).where(
                    Invoice.company_id == company_id,
                    Invoice.status.in_(("issued", "partially_paid", "paid")),
                    Invoice.issue_date >= date_from,
                    Invoice.issue_date <= date_to,
                )
            )
        ).all()
    )
    output_vat = Decimal("0")
    for inv in invoices:
        rate = await _fx_to_azn(session, inv.currency, inv.issue_date or date_to)
        vat_azn = quantize_currency(inv.tax_total * rate, "AZN")
        output_vat += -vat_azn if inv.doc_type == "credit_note" else vat_azn

    bills = list(
        (
            await session.scalars(
                select(PurchaseBill).where(
                    PurchaseBill.company_id == company_id,
                    PurchaseBill.status.in_(("posted", "partially_paid", "paid")),
                    PurchaseBill.bill_date >= date_from,
                    PurchaseBill.bill_date <= date_to,
                    PurchaseBill.tax_total > 0,
                )
            )
        ).all()
    )
    bill_ids = [b.id for b in bills]
    pays = (
        list(
            (
                await session.scalars(
                    select(PurchasePayment).where(PurchasePayment.bill_id.in_(bill_ids))
                )
            ).all()
        )
        if bill_ids
        else []
    )
    pays_by_bill: dict[UUID, list[PurchasePayment]] = {bid: [] for bid in bill_ids}
    for p in pays:
        pays_by_bill[p.bill_id].append(p)

    eligible_vat = Decimal("0")
    ineligible_vat = Decimal("0")
    eligible_cnt = 0
    ineligible_cnt = 0

    for b in bills:
        rate = await _fx_to_azn(session, b.currency, b.bill_date or date_to)
        bill_vat_azn = quantize_currency(b.tax_total * rate, "AZN")
        b_pays = pays_by_bill[b.id]
        has_eqaime = bool(b.eqaime_number and b.eqaime_number.strip())
        non_cash_principal = sum(
            (
                (p.principal_amount if p.principal_amount is not None else p.amount)
                for p in b_pays
                if p.method != "cash"
            ),
            Decimal("0"),
        )
        vat_dep_paid = sum((p.vat_deposit_amount for p in b_pays), Decimal("0"))
        if has_eqaime and non_cash_principal > 0 and vat_dep_paid >= b.tax_total:
            eligible_vat += bill_vat_azn
            eligible_cnt += 1
        else:
            ineligible_vat += bill_vat_azn
            ineligible_cnt += 1

    output_vat = quantize_currency(output_vat, "AZN").quantize(MONEY_SCALE)
    eligible_vat = quantize_currency(eligible_vat, "AZN").quantize(MONEY_SCALE)
    ineligible_vat = quantize_currency(ineligible_vat, "AZN").quantize(MONEY_SCALE)
    net_payable = quantize_currency(output_vat - eligible_vat, "AZN").quantize(MONEY_SCALE)
    return VatArt175SummaryOut(
        company_id=company_id,
        date_from=date_from,
        date_to=date_to,
        output_vat_azn=output_vat,
        eligible_input_vat_azn=eligible_vat,
        ineligible_input_vat_azn=ineligible_vat,
        net_vat_payable_azn=net_payable,
        eligible_bill_count=eligible_cnt,
        ineligible_bill_count=ineligible_cnt,
    )


@az_tax_2026_router.get("/tax-return.xlsx")
async def export_az_tax_return_xlsx(
    company_id: UUID,
    date_from: date,
    date_to: date,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Multi-sheet AZ 2026 Tax Return working pack (VAT Art. 175 + Simplified 2% + Turnover)."""
    summary = await vat_art175_summary(
        company_id=company_id, date_from=date_from, date_to=date_to, actor=actor, session=session
    )
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    invoices = list(
        (
            await session.scalars(
                select(Invoice)
                .where(
                    Invoice.company_id == company_id,
                    Invoice.status.in_(("issued", "partially_paid", "paid")),
                    Invoice.issue_date >= date_from,
                    Invoice.issue_date <= date_to,
                )
                .order_by(Invoice.issue_date.asc())
            )
        ).all()
    )

    wb = Workbook()
    ws_sum = wb.active
    assert ws_sum is not None
    ws_sum.title = "VAT_Art175_Summary"
    ws_sum.append(["CoreBase Azerbaijan 2026 Tax Return Working Pack"])
    ws_sum.append(["Company", company.name, "VOEN", company.tax_id or ""])
    ws_sum.append(
        [
            "Period",
            f"{date_from.isoformat()} .. {date_to.isoformat()}",
            "Regime",
            company.tax_regime,
        ]
    )
    ws_sum.append([])
    ws_sum.append(["Metric", "Amount (AZN)"])
    ws_sum.append(["Output VAT (Sales)", float(summary.output_vat_azn)])
    ws_sum.append(["Eligible Input VAT (Art. 175)", float(summary.eligible_input_vat_azn)])
    ws_sum.append(
        [
            "Ineligible Input VAT (Missing e-Qaime / VAT Deposit)",
            float(summary.ineligible_input_vat_azn),
        ]
    )
    ws_sum.append(["Net VAT Payable / (Credit)", float(summary.net_vat_payable_azn)])

    ws_out = wb.create_sheet("Output_Sales_Register")
    ws_out.append(
        ["Date", "Invoice No", "e-Qaime No", "Currency", "Subtotal", "VAT", "Grand Total"]
    )
    total_sub = Decimal("0")
    for inv in invoices:
        sign = Decimal("-1") if inv.doc_type == "credit_note" else Decimal("1")
        total_sub += sign * inv.subtotal
        ws_out.append(
            [
                inv.issue_date.isoformat() if inv.issue_date else "",
                inv.invoice_number or "",
                inv.eqaime_number or "",
                inv.currency,
                float(sign * inv.subtotal),
                float(sign * inv.tax_total),
                float(sign * inv.grand_total),
            ]
        )

    ws_simp = wb.create_sheet("Simplified_Tax_2pct")
    ws_simp.append(["Metric", "Amount (AZN)"])
    simp_tax = quantize_currency(max(Decimal("0"), total_sub) * Decimal("0.02"), "AZN")
    ws_simp.append(["Gross Taxable Turnover", float(total_sub)])
    ws_simp.append(["Simplified Tax Rate (%)", 2.0])
    ws_simp.append(["Simplified Tax Payable (2%)", float(simp_tax)])

    buf = io.BytesIO()
    wb.save(buf)
    fname = f"az-tax-return-{company.code}-{date_from.isoformat()}-{date_to.isoformat()}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@az_eqaime_invoicing_router.get("/invoices/{invoice_id}/eqaime.xml")
async def export_invoice_eqaime_xml(
    invoice_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Export an issued invoice / credit note as DVX e-Qaimə XML and mark status xml_exported."""
    inv = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if inv is None:
        raise NotFoundError("Invoice not found.")
    await PolicyService.require(session, actor, "invoicing.invoice.read", company_id=inv.company_id)
    if inv.status == "draft":
        raise ConflictError("Issue the invoice before exporting DVX e-Qaimə XML.")

    company = await session.get(Company, inv.company_id)
    party = await session.get(Party, inv.party_id)
    lines = list(
        (
            await session.scalars(
                select(InvoiceLine)
                .where(InvoiceLine.invoice_id == inv.id)
                .order_by(InvoiceLine.line_no.asc())
            )
        ).all()
    )
    xml_bytes = build_eqaime_xml(
        invoice_number=inv.invoice_number or str(inv.id),
        eqaime_number=inv.eqaime_number,
        issue_date=inv.issue_date or datetime.now(UTC).date(),
        seller_voen=(company.tax_id or "") if company else "",
        seller_name=(company.name or "") if company else "",
        buyer_voen=(party.tax_id or "") if party else "",
        buyer_name=(party.name or "") if party else "",
        currency=inv.currency,
        lines=[
            EqaimeLineData(
                item_code=ln.item_code,
                description=ln.description,
                unit=ln.unit,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                tax_rate=ln.tax_rate,
                line_subtotal=ln.line_subtotal,
                line_tax=ln.line_tax,
                line_total=ln.line_total,
            )
            for ln in lines
        ],
        subtotal=inv.subtotal,
        tax_total=inv.tax_total,
        grand_total=inv.grand_total,
        is_credit_note=inv.doc_type == "credit_note",
    )
    if inv.eqaime_status == "draft":
        inv.eqaime_status = "xml_exported"
        AuditService.record(
            session,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="invoicing.eqaime.exported",
            resource_type="invoice",
            resource_id=inv.id,
            payload={"invoice_number": inv.invoice_number},
        )
        await session.commit()

    fname = f"eqaime-{inv.invoice_number or inv.id}.xml"
    return Response(
        content=xml_bytes,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@az_eqaime_purchase_router.post(
    "/bills/import-eqaime-xml",
    response_model=VendorBillOut,
    status_code=status.HTTP_201_CREATED,
)
async def import_vendor_bill_eqaime_xml(
    company_id: UUID,
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VendorBillOut:
    """Import an incoming vendor DVX e-Qaimə XML file directly into a draft Vendor Bill."""
    await PolicyService.require(session, actor, "purchase.bill.write", company_id=company_id)
    raw = await read_upload_limited(file, max_bytes=_MAX_XML_BYTES, label="e-Qaimə XML")
    parsed = parse_eqaime_xml(raw)

    vendor: Party | None = None
    if parsed.seller_voen:
        vendor = await session.scalar(
            select(Party).where(Party.tax_id == parsed.seller_voen, Party.is_active.is_(True))
        )
    if vendor is None:
        await PolicyService.require(session, actor, "core.party.write")
        vendor = Party(
            tenant_id=actor.tenant_id,
            party_type="organization",
            name=parsed.seller_name or f"Vendor {parsed.seller_voen or 'XML'}",
            tax_id=parsed.seller_voen,
            is_vendor=True,
        )
        session.add(vendor)
        await session.flush()

    bill_data = VendorBillCreate(
        company_id=company_id,
        party_id=vendor.id,
        vendor_ref=parsed.eqaime_number,
        eqaime_number=parsed.eqaime_number,
        currency=parsed.currency,
        due_date=(parsed.issue_date or datetime.now(UTC).date()) + timedelta(days=30),
        notes=f"Imported from e-Qaimə XML ({file.filename or 'upload.xml'})",
        lines=[
            PurchaseLineInput(
                item_code=ln.item_code,
                description=ln.description,
                unit=ln.unit,
                quantity=format(ln.quantity, "f"),
                unit_price=format(ln.unit_price, "f"),
                tax_rate=format(ln.tax_rate, "f"),
            )
            for ln in parsed.lines
        ],
    )
    from corebase.modules.purchase.schemas import PurchaseLineOut, SupplierPaymentOut

    bill, lines, payments = await purchase_service.create_bill(session, actor, bill_data)
    out = VendorBillOut.model_validate(bill)
    out.lines = [PurchaseLineOut.model_validate(x) for x in lines]
    out.payments = [SupplierPaymentOut.model_validate(p) for p in payments]
    return out
