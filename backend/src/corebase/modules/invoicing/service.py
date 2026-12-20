"""Invoicing & Payments services (exact decimal math, immutable issued docs)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company, Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.invoicing.models import Invoice, InvoiceLine, Payment
from corebase.modules.invoicing.schemas import (
    CurrencyAgingSummary,
    CustomerAgingRow,
    InvoiceCreate,
    InvoiceLineInput,
    InvoiceUpdate,
    PaymentCreate,
    PaymentLedgerRow,
)

MAX_PAGE_LIMIT = 100
HUNDRED = Decimal("100")


def _compute_line(
    item: InvoiceLineInput,
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]:
    qty = parse_exact_decimal(item.quantity).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    price = parse_exact_decimal(item.unit_price).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    rate = parse_exact_decimal(item.tax_rate).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    sub = (qty * price).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    tax = (sub * rate / HUNDRED).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    tot = (sub + tax).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    return qty, price, rate, sub, tax, tot


async def _load_details(
    session: AsyncSession, invoice_id: UUID
) -> tuple[list[InvoiceLine], list[Payment]]:
    lines = list(
        (
            await session.scalars(
                select(InvoiceLine)
                .where(InvoiceLine.invoice_id == invoice_id)
                .order_by(InvoiceLine.line_no.asc())
            )
        ).all()
    )
    payments = list(
        (
            await session.scalars(
                select(Payment)
                .where(Payment.invoice_id == invoice_id)
                .order_by(Payment.payment_date.asc(), Payment.created_at.asc())
            )
        ).all()
    )
    return lines, payments


async def list_invoices(
    session: AsyncSession,
    actor: Actor,
    *,
    status: str | None = None,
    party_id: UUID | None = None,
    doc_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[Invoice, list[InvoiceLine], list[Payment]]], int]:
    await PolicyService.require(session, actor, "invoicing.invoice.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if status:
        filters.append(Invoice.status == status)
    if party_id is not None:
        filters.append(Invoice.party_id == party_id)
    if doc_type:
        filters.append(Invoice.doc_type == doc_type)

    total = int((await session.scalar(select(func.count(Invoice.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(Invoice)
                .where(*filters)
                .order_by(Invoice.created_at.desc(), Invoice.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    if not rows:
        return [], total
    inv_ids = [inv.id for inv in rows]
    all_lines = (
        await session.scalars(
            select(InvoiceLine)
            .where(InvoiceLine.invoice_id.in_(inv_ids))
            .order_by(InvoiceLine.invoice_id.asc(), InvoiceLine.line_no.asc())
        )
    ).all()
    all_payments = (
        await session.scalars(
            select(Payment)
            .where(Payment.invoice_id.in_(inv_ids))
            .order_by(Payment.payment_date.asc(), Payment.created_at.asc())
        )
    ).all()
    lines_by_inv: dict[UUID, list[InvoiceLine]] = {iid: [] for iid in inv_ids}
    for ln in all_lines:
        lines_by_inv[ln.invoice_id].append(ln)
    pays_by_inv: dict[UUID, list[Payment]] = {iid: [] for iid in inv_ids}
    for pay in all_payments:
        pays_by_inv[pay.invoice_id].append(pay)
    return [(inv, lines_by_inv[inv.id], pays_by_inv[inv.id]) for inv in rows], total


async def get_invoice(
    session: AsyncSession, actor: Actor, invoice_id: UUID
) -> tuple[Invoice, list[InvoiceLine], list[Payment]]:
    inv = await session.get(Invoice, invoice_id)
    if inv is None:
        await PolicyService.require(session, actor, "invoicing.invoice.read")
        raise NotFoundError("Invoice not found.")
    await PolicyService.require(session, actor, "invoicing.invoice.read", company_id=inv.company_id)
    lines, payments = await _load_details(session, inv.id)
    return inv, lines, payments


async def create_invoice(
    session: AsyncSession, actor: Actor, data: InvoiceCreate
) -> tuple[Invoice, list[InvoiceLine], list[Payment]]:
    await PolicyService.require(
        session, actor, "invoicing.invoice.write", company_id=data.company_id
    )
    if data.idempotency_key:
        existing = await session.scalar(
            select(Invoice).where(Invoice.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            existing_lines, existing_payments = await _load_details(session, existing.id)
            return existing, existing_lines, existing_payments

    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    party = await session.get(Party, data.party_id)
    if party is None or not party.is_active:
        raise NotFoundError("Active customer party not found.")

    inv = Invoice(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        party_id=data.party_id,
        doc_type="invoice",
        currency=data.currency,
        due_date=data.due_date,
        source_ref=data.source_ref,
        eqaime_number=data.eqaime_number,
        contract_number=data.contract_number,
        contract_date=data.contract_date,
        notes=data.notes,
        idempotency_key=data.idempotency_key,
    )
    session.add(inv)
    await session.flush()

    subtotal = Decimal("0")
    tax_total = Decimal("0")
    lines: list[InvoiceLine] = []
    for idx, line_in in enumerate(data.lines, start=1):
        qty, price, rate, sub, tax, tot = _compute_line(line_in)
        subtotal += sub
        tax_total += tax
        row = InvoiceLine(
            tenant_id=actor.tenant_id,
            invoice_id=inv.id,
            line_no=idx,
            item_code=line_in.item_code,
            description=line_in.description,
            unit=line_in.unit,
            quantity=qty,
            unit_price=price,
            tax_rate=rate,
            line_subtotal=sub,
            line_tax=tax,
            line_total=tot,
        )
        session.add(row)
        lines.append(row)

    grand = (subtotal + tax_total).quantize(MONEY_SCALE)
    inv.subtotal = subtotal.quantize(MONEY_SCALE)
    inv.tax_total = tax_total.quantize(MONEY_SCALE)
    inv.grand_total = grand
    inv.amount_paid = Decimal("0").quantize(MONEY_SCALE)
    inv.amount_due = grand

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="invoicing.invoice.created",
        resource_type="invoice",
        resource_id=inv.id,
        payload={"grand_total": format(grand, "f"), "currency": inv.currency},
    )
    await session.commit()
    return inv, lines, []


async def update_invoice(
    session: AsyncSession, actor: Actor, invoice_id: UUID, data: InvoiceUpdate
) -> tuple[Invoice, list[InvoiceLine], list[Payment]]:
    inv = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if inv is None:
        raise NotFoundError("Invoice not found.")
    await PolicyService.require(
        session, actor, "invoicing.invoice.write", company_id=inv.company_id
    )
    if inv.status != "draft":
        raise ConflictError("Issued invoices are immutable; create a credit note instead.")
    if inv.version != data.version:
        raise ConflictError("Invoice was modified concurrently; reload and retry.")

    if data.due_date is not None:
        inv.due_date = data.due_date
    if data.eqaime_number is not None:
        inv.eqaime_number = data.eqaime_number
    if data.contract_number is not None:
        inv.contract_number = data.contract_number
    if data.contract_date is not None:
        inv.contract_date = data.contract_date
    if data.notes is not None:
        inv.notes = data.notes
    if data.lines is not None:
        await session.execute(delete(InvoiceLine).where(InvoiceLine.invoice_id == inv.id))
        subtotal = Decimal("0")
        tax_total = Decimal("0")
        for idx, line_in in enumerate(data.lines, start=1):
            qty, price, rate, sub, tax, tot = _compute_line(line_in)
            subtotal += sub
            tax_total += tax
            session.add(
                InvoiceLine(
                    tenant_id=actor.tenant_id,
                    invoice_id=inv.id,
                    line_no=idx,
                    item_code=line_in.item_code,
                    description=line_in.description,
                    unit=line_in.unit,
                    quantity=qty,
                    unit_price=price,
                    tax_rate=rate,
                    line_subtotal=sub,
                    line_tax=tax,
                    line_total=tot,
                )
            )
        grand = (subtotal + tax_total).quantize(MONEY_SCALE)
        inv.subtotal = subtotal.quantize(MONEY_SCALE)
        inv.tax_total = tax_total.quantize(MONEY_SCALE)
        inv.grand_total = grand
        inv.amount_due = grand

    inv.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="invoicing.invoice.updated",
        resource_type="invoice",
        resource_id=inv.id,
        payload={"version": inv.version},
    )
    await session.flush()
    lines, payments = await _load_details(session, inv.id)
    await session.commit()
    return inv, lines, payments


async def update_invoice_fiscal_ref(
    session: AsyncSession,
    actor: Actor,
    invoice_id: UUID,
    *,
    eqaime_number: str | None,
    contract_number: str | None,
    contract_date: date | None,
) -> tuple[Invoice, list[InvoiceLine], list[Payment]]:
    """Record or update non-financial fiscal references (E-qaimə №, contract) on an invoice."""
    company_id = await session.scalar(select(Invoice.company_id).where(Invoice.id == invoice_id))
    if company_id is None:
        await PolicyService.require(session, actor, "invoicing.invoice.write")
        raise NotFoundError("Invoice not found.")
    await PolicyService.require(session, actor, "invoicing.invoice.write", company_id=company_id)

    inv = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if inv is None:
        raise NotFoundError("Invoice not found.")
    if inv.status == "void":
        raise ConflictError("Cannot update references on a voided invoice.")

    inv.eqaime_number = eqaime_number
    if contract_number is not None:
        inv.contract_number = contract_number
    if contract_date is not None:
        inv.contract_date = contract_date
    inv.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="invoicing.invoice.fiscal_ref_updated",
        resource_type="invoice",
        resource_id=inv.id,
        payload={
            "eqaime_number": inv.eqaime_number,
            "contract_number": inv.contract_number,
        },
    )
    await session.flush()
    lines, payments = await _load_details(session, inv.id)
    await session.commit()
    return inv, lines, payments


async def issue_invoice(
    session: AsyncSession, actor: Actor, invoice_id: UUID
) -> tuple[Invoice, list[InvoiceLine], list[Payment]]:
    company_id = await session.scalar(select(Invoice.company_id).where(Invoice.id == invoice_id))
    if company_id is None:
        await PolicyService.require(session, actor, "invoicing.invoice.write")
        raise NotFoundError("Invoice not found.")
    await PolicyService.require(session, actor, "invoicing.invoice.write", company_id=company_id)

    inv = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if inv is None:
        raise NotFoundError("Invoice not found.")
    if inv.status == "issued":
        lines, payments = await _load_details(session, inv.id)
        return inv, lines, payments
    if inv.status != "draft":
        raise ConflictError(f"Cannot issue invoice in status '{inv.status}'.")

    lines, payments = await _load_details(session, inv.id)
    if not lines:
        raise ConflictError("Cannot issue an empty invoice.")

    inv.invoice_number = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=inv.company_id, doc_type="INV"
    )
    inv.issue_date = datetime.now(UTC).date()
    inv.status = "paid" if inv.grand_total == Decimal("0") else "issued"
    inv.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="invoicing.invoice.issued",
        resource_type="invoice",
        resource_id=inv.id,
        payload={"invoice_number": inv.invoice_number, "grand_total": format(inv.grand_total, "f")},
    )
    await session.commit()
    return inv, lines, payments


async def void_invoice(
    session: AsyncSession, actor: Actor, invoice_id: UUID
) -> tuple[Invoice, list[InvoiceLine], list[Payment]]:
    company_id = await session.scalar(select(Invoice.company_id).where(Invoice.id == invoice_id))
    if company_id is None:
        await PolicyService.require(session, actor, "invoicing.invoice.write")
        raise NotFoundError("Invoice not found.")
    await PolicyService.require(session, actor, "invoicing.invoice.write", company_id=company_id)

    inv = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if inv is None:
        raise NotFoundError("Invoice not found.")
    if inv.amount_paid > Decimal("0"):
        raise ConflictError("Cannot void an invoice with recorded payments; issue a credit note.")
    if inv.status == "void":
        lines, payments = await _load_details(session, inv.id)
        return inv, lines, payments

    inv.status = "void"
    inv.amount_due = Decimal("0").quantize(MONEY_SCALE)
    inv.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="invoicing.invoice.voided",
        resource_type="invoice",
        resource_id=inv.id,
    )
    await session.flush()
    lines, payments = await _load_details(session, inv.id)
    await session.commit()
    return inv, lines, payments


async def record_payment(
    session: AsyncSession, actor: Actor, invoice_id: UUID, data: PaymentCreate
) -> tuple[Invoice, Payment]:
    company_id = await session.scalar(select(Invoice.company_id).where(Invoice.id == invoice_id))
    if company_id is None:
        await PolicyService.require(session, actor, "invoicing.payment.write")
        raise NotFoundError("Invoice not found.")
    await PolicyService.require(session, actor, "invoicing.payment.write", company_id=company_id)

    inv = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if inv is None:
        raise NotFoundError("Invoice not found.")

    if data.idempotency_key:
        existing = await session.scalar(
            select(Payment).where(Payment.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            if existing.invoice_id != inv.id:
                raise ConflictError("Idempotency key was already used for a different invoice.")
            return inv, existing

    if inv.doc_type != "invoice":
        raise ConflictError("Payments can only be recorded against customer invoices.")
    if inv.status not in ("issued", "partially_paid"):
        raise ConflictError(f"Cannot record payment for invoice in status '{inv.status}'.")

    amount = parse_exact_decimal(data.amount).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    if amount > inv.amount_due:
        raise ConflictError(
            f"Payment ({format(amount, 'f')}) exceeds remaining balance "
            f"({format(inv.amount_due, 'f')})."
        )

    payment = Payment(
        tenant_id=actor.tenant_id,
        company_id=inv.company_id,
        invoice_id=inv.id,
        payment_date=data.payment_date,
        amount=amount,
        currency=inv.currency,
        method=data.method,
        reference=data.reference,
        notes=data.notes,
        idempotency_key=data.idempotency_key,
    )
    session.add(payment)
    await session.flush()

    inv.amount_paid = (inv.amount_paid + amount).quantize(MONEY_SCALE)
    inv.amount_due = (inv.grand_total - inv.amount_paid).quantize(MONEY_SCALE)
    inv.status = "paid" if inv.amount_due == Decimal("0") else "partially_paid"
    inv.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="invoicing.payment.recorded",
        resource_type="payment",
        resource_id=payment.id,
        payload={
            "invoice_id": str(inv.id),
            "amount": format(amount, "f"),
            "currency": inv.currency,
            "remaining_due": format(inv.amount_due, "f"),
        },
    )
    await session.commit()
    return inv, payment


async def issue_credit_note(
    session: AsyncSession, actor: Actor, invoice_id: UUID
) -> tuple[Invoice, list[InvoiceLine]]:
    company_id = await session.scalar(select(Invoice.company_id).where(Invoice.id == invoice_id))
    if company_id is None:
        await PolicyService.require(session, actor, "invoicing.invoice.write")
        raise NotFoundError("Invoice not found.")
    await PolicyService.require(session, actor, "invoicing.invoice.write", company_id=company_id)

    orig = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if orig is None:
        raise NotFoundError("Invoice not found.")
    if orig.doc_type != "invoice" or orig.status not in ("issued", "partially_paid", "paid"):
        raise ConflictError("Credit notes can only be issued for issued or paid invoices.")

    existing_cn = await session.scalar(
        select(Invoice).where(
            Invoice.doc_type == "credit_note",
            Invoice.credited_invoice_id == orig.id,
        )
    )
    if existing_cn is not None:
        raise ConflictError(
            f"Credit note ({existing_cn.invoice_number}) already exists for this invoice."
        )

    orig_lines, _ = await _load_details(session, orig.id)
    cn_number = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=orig.company_id, doc_type="CN"
    )
    cn = Invoice(
        tenant_id=actor.tenant_id,
        company_id=orig.company_id,
        party_id=orig.party_id,
        doc_type="credit_note",
        credited_invoice_id=orig.id,
        source_ref=orig.invoice_number,
        invoice_number=cn_number,
        currency=orig.currency,
        status="issued",
        issue_date=datetime.now(UTC).date(),
        notes=f"Credit note for {orig.invoice_number}",
        subtotal=orig.subtotal,
        tax_total=orig.tax_total,
        grand_total=orig.grand_total,
        amount_paid=Decimal("0").quantize(MONEY_SCALE),
        amount_due=Decimal("0").quantize(MONEY_SCALE),
    )
    session.add(cn)
    await session.flush()

    cn_lines: list[InvoiceLine] = []
    for ln in orig_lines:
        row = InvoiceLine(
            tenant_id=actor.tenant_id,
            invoice_id=cn.id,
            line_no=ln.line_no,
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
        session.add(row)
        cn_lines.append(row)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="invoicing.credit_note.issued",
        resource_type="invoice",
        resource_id=cn.id,
        payload={"credited_invoice_id": str(orig.id), "credit_note_number": cn_number},
    )
    await session.commit()
    return cn, cn_lines


async def unpaid_summary_by_currency(
    session: AsyncSession, actor: Actor, *, as_of: date | None = None
) -> list[CurrencyAgingSummary]:
    await PolicyService.require(session, actor, "invoicing.invoice.read")
    today = as_of or datetime.now(UTC).date()
    is_overdue = (Invoice.due_date.is_not(None)) & (Invoice.due_date < today)

    agg_q = (
        select(
            Invoice.currency,
            func.count(Invoice.id),
            func.coalesce(func.sum(case((is_overdue, 1), else_=0)), 0),
            func.coalesce(func.sum(Invoice.amount_due), 0),
            func.coalesce(func.sum(case((is_overdue, Invoice.amount_due), else_=0)), 0),
        )
        .where(
            Invoice.doc_type == "invoice",
            Invoice.status.in_(("issued", "partially_paid")),
            Invoice.amount_due > 0,
        )
        .group_by(Invoice.currency)
        .order_by(Invoice.currency.asc())
    )
    return [
        CurrencyAgingSummary(
            currency=cur,
            open_count=int(open_cnt),
            overdue_count=int(overdue_cnt),
            total_due=Decimal(str(tot_due)).quantize(MONEY_SCALE),
            overdue_due=Decimal(str(ov_due)).quantize(MONEY_SCALE),
        )
        for cur, open_cnt, overdue_cnt, tot_due, ov_due in (await session.execute(agg_q)).all()
    ]


async def list_payments_ledger(
    session: AsyncSession,
    actor: Actor,
    *,
    method: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[PaymentLedgerRow], int]:
    await PolicyService.require(session, actor, "invoicing.invoice.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if method:
        filters.append(Payment.method == method)

    total = int((await session.scalar(select(func.count(Payment.id)).where(*filters))) or 0)
    q = (
        select(Payment, Invoice.invoice_number, Invoice.party_id)
        .join(
            Invoice,
            (Invoice.tenant_id == Payment.tenant_id) & (Invoice.id == Payment.invoice_id),
        )
        .where(*filters)
        .order_by(Payment.payment_date.desc(), Payment.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        PaymentLedgerRow(
            id=pay.id,
            invoice_id=pay.invoice_id,
            invoice_number=inv_num,
            party_id=party_id,
            payment_date=pay.payment_date,
            amount=pay.amount,
            currency=pay.currency,
            method=pay.method,
            reference=pay.reference,
            created_at=pay.created_at,
        )
        for pay, inv_num, party_id in (await session.execute(q)).all()
    ]
    return items, total


async def receivables_aging(
    session: AsyncSession, actor: Actor, *, as_of: date | None = None
) -> list[CustomerAgingRow]:
    await PolicyService.require(session, actor, "invoicing.invoice.read")
    today = as_of or datetime.now(UTC).date()
    d30 = today - timedelta(days=30)
    d60 = today - timedelta(days=60)

    is_current = (Invoice.due_date.is_(None)) | (Invoice.due_date >= today)
    is_1_30 = (Invoice.due_date < today) & (Invoice.due_date >= d30)
    is_31_60 = (Invoice.due_date < d30) & (Invoice.due_date >= d60)
    is_61_plus = Invoice.due_date < d60

    agg_q = (
        select(
            Invoice.party_id,
            Invoice.currency,
            func.coalesce(func.sum(case((is_current, Invoice.amount_due), else_=0)), 0),
            func.coalesce(func.sum(case((is_1_30, Invoice.amount_due), else_=0)), 0),
            func.coalesce(func.sum(case((is_31_60, Invoice.amount_due), else_=0)), 0),
            func.coalesce(func.sum(case((is_61_plus, Invoice.amount_due), else_=0)), 0),
            func.coalesce(func.sum(Invoice.amount_due), 0),
        )
        .where(
            Invoice.doc_type == "invoice",
            Invoice.status.in_(("issued", "partially_paid")),
            Invoice.amount_due > 0,
        )
        .group_by(Invoice.party_id, Invoice.currency)
        .order_by(Invoice.currency.asc(), Invoice.party_id.asc())
    )
    return [
        CustomerAgingRow(
            party_id=party_id,
            currency=currency,
            current_due=Decimal(str(b0)).quantize(MONEY_SCALE),
            days_1_30=Decimal(str(b1)).quantize(MONEY_SCALE),
            days_31_60=Decimal(str(b2)).quantize(MONEY_SCALE),
            days_61_plus=Decimal(str(b3)).quantize(MONEY_SCALE),
            total_due=Decimal(str(tot)).quantize(MONEY_SCALE),
        )
        for party_id, currency, b0, b1, b2, b3, tot in (await session.execute(agg_q)).all()
    ]
