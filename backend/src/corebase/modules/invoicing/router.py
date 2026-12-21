"""Invoicing & Payments FastAPI routes."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.models import Company, Party
from corebase.core.pdf import render_document_pdf
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.invoicing import service
from corebase.modules.invoicing.models import Invoice, InvoiceLine, Payment
from corebase.modules.invoicing.schemas import (
    CreditNoteCreate,
    CurrencyAgingSummary,
    CustomerAgingRow,
    InvoiceCreate,
    InvoiceFiscalRefUpdate,
    InvoiceLineOut,
    InvoiceOut,
    InvoiceUpdate,
    PaymentCreate,
    PaymentLedgerRow,
    PaymentOut,
)

invoicing_router = APIRouter(prefix="/api/v1/invoicing", tags=["invoicing"])


def _invoice_out(inv: Invoice, lines: list[InvoiceLine], payments: list[Payment]) -> InvoiceOut:
    out = InvoiceOut.model_validate(inv)
    out.lines = [InvoiceLineOut.model_validate(ln) for ln in lines]
    out.payments = [PaymentOut.model_validate(p) for p in payments]
    return out


@invoicing_router.get("/summary", response_model=list[CurrencyAgingSummary])
async def invoices_summary(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[CurrencyAgingSummary]:
    return await service.unpaid_summary_by_currency(session, actor, company_id=company_id)


@invoicing_router.get("/payments", response_model=PaginatedResponse[PaymentLedgerRow])
async def payments_ledger_list(
    company_id: UUID | None = None,
    method: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[PaymentLedgerRow]:
    rows, total = await service.list_payments_ledger(
        session, actor, company_id=company_id, method=method, limit=limit, offset=offset
    )
    return PaginatedResponse(items=rows, total=total, limit=limit, offset=offset)


@invoicing_router.get("/aging", response_model=list[CustomerAgingRow])
async def receivables_aging_report(
    company_id: UUID | None = None,
    as_of: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[CustomerAgingRow]:
    return await service.receivables_aging(session, actor, company_id=company_id, as_of=as_of)


@invoicing_router.get("/invoices", response_model=PaginatedResponse[InvoiceOut])
async def invoices_list(
    company_id: UUID | None = None,
    inv_status: str | None = Query(default=None, alias="status"),
    party_id: UUID | None = None,
    doc_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[InvoiceOut]:
    rows, total = await service.list_invoices(
        session,
        actor,
        company_id=company_id,
        status=inv_status,
        party_id=party_id,
        doc_type=doc_type,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[_invoice_out(inv, lines, payments) for inv, lines, payments in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@invoicing_router.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
async def invoices_create(
    body: InvoiceCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    inv, lines, payments = await service.create_invoice(session, actor, body)
    return _invoice_out(inv, lines, payments)


@invoicing_router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
async def invoices_get(
    invoice_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    inv, lines, payments = await service.get_invoice(session, actor, invoice_id)
    return _invoice_out(inv, lines, payments)


@invoicing_router.patch("/invoices/{invoice_id}", response_model=InvoiceOut)
async def invoices_update(
    invoice_id: UUID,
    body: InvoiceUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    inv, lines, payments = await service.update_invoice(session, actor, invoice_id, body)
    return _invoice_out(inv, lines, payments)


@invoicing_router.patch("/invoices/{invoice_id}/fiscal-ref", response_model=InvoiceOut)
async def invoices_update_fiscal_ref(
    invoice_id: UUID,
    body: InvoiceFiscalRefUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    inv, lines, payments = await service.update_invoice_fiscal_ref(session, actor, invoice_id, body)
    return _invoice_out(inv, lines, payments)


@invoicing_router.post("/invoices/{invoice_id}/issue", response_model=InvoiceOut)
async def invoices_issue(
    invoice_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    inv, lines, payments = await service.issue_invoice(session, actor, invoice_id)
    return _invoice_out(inv, lines, payments)


@invoicing_router.post("/invoices/{invoice_id}/void", response_model=InvoiceOut)
async def invoices_void(
    invoice_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    inv, lines, payments = await service.void_invoice(session, actor, invoice_id)
    return _invoice_out(inv, lines, payments)


@invoicing_router.post(
    "/invoices/{invoice_id}/payments",
    response_model=PaymentOut,
    status_code=status.HTTP_201_CREATED,
)
async def invoices_record_payment(
    invoice_id: UUID,
    body: PaymentCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaymentOut:
    _, payment = await service.record_payment(session, actor, invoice_id, body)
    return PaymentOut.model_validate(payment)


@invoicing_router.post(
    "/invoices/{invoice_id}/credit-note",
    response_model=InvoiceOut,
    status_code=status.HTTP_201_CREATED,
)
async def invoices_credit_note(
    invoice_id: UUID,
    body: CreditNoteCreate | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    cn, lines = await service.issue_credit_note(session, actor, invoice_id, body)
    return _invoice_out(cn, lines, [])


@invoicing_router.get("/invoices/{invoice_id}/pdf")
async def invoices_download_pdf(
    invoice_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Server-side printable A4 PDF for an invoice or credit note."""
    inv, lines, _payments = await service.get_invoice(session, actor, invoice_id)
    company = await session.get(Company, inv.company_id)
    party = await session.get(Party, inv.party_id)
    doc_label = "CREDIT NOTE" if inv.doc_type == "credit_note" else "INVOICE"
    number = inv.invoice_number or f"DRAFT-{str(inv.id)[:8]}"
    meta = [
        ("Document", f"{doc_label} {number}"),
        ("Status", inv.status.upper()),
        (
            "Seller",
            f"{company.name if company else ''} (VOEN: {company.tax_id or '-'})"
            if company
            else "-",
        ),
        (
            "Customer",
            f"{party.name if party else '-'} (VOEN: {party.tax_id or '-'})" if party else "-",
        ),
        ("Issue Date", inv.issue_date.isoformat() if inv.issue_date else "Draft"),
        ("Due Date", inv.due_date.isoformat() if inv.due_date else "-"),
    ]
    if inv.eqaime_number:
        meta.append(("E-Qaime No.", inv.eqaime_number))
    if company and company.iban:
        meta.append(("Bank / IBAN", f"{company.bank_name or ''} {company.iban}".strip()))

    pdf_bytes = render_document_pdf(
        title=f"{doc_label} {number}",
        subtitle=company.name if company else "CoreBase ERP",
        meta_pairs=meta,
        columns=[
            ("Description", 215),
            ("Qty", 55),
            ("Unit Price", 85),
            ("Tax %", 55),
            ("Total", 95),
        ],
        rows=[
            [
                ln.description,
                f"{ln.quantity:.2f}",
                f"{ln.unit_price:.2f}",
                f"{ln.tax_rate:.1f}%",
                f"{ln.line_total:.2f} {inv.currency}",
            ]
            for ln in lines
        ],
        totals=[
            ("Subtotal", f"{inv.subtotal:.2f} {inv.currency}"),
            ("Tax", f"{inv.tax_total:.2f} {inv.currency}"),
            ("Grand Total", f"{inv.grand_total:.2f} {inv.currency}"),
            ("Amount Paid", f"{inv.amount_paid:.2f} {inv.currency}"),
            ("Balance Due", f"{inv.amount_due:.2f} {inv.currency}"),
        ],
    )
    safe_name = number.replace("/", "-")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )
