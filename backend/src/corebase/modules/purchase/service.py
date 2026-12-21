"""Purchase domain services: POs, Vendor Bills, and append-only Supplier Payments."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.hooks import emit_hook
from corebase.core.models import Company, Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.purchase.models import (
    PurchaseBill,
    PurchaseBillLine,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchasePayment,
)
from corebase.modules.purchase.schemas import (
    PurchaseLineInput,
    PurchaseOrderCreate,
    PurchaseOrderUpdate,
    SupplierPaymentCreate,
    VendorAgingRow,
    VendorBillCreate,
    VendorBillUpdate,
)

MAX_PAGE_LIMIT = 100
HUNDRED = Decimal("100")


def _compute_line(
    item: PurchaseLineInput,
    currency: str = "AZN",
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]:
    qty = parse_exact_decimal(item.quantity).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    price = parse_exact_decimal(item.unit_price).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    disc = parse_exact_decimal(item.discount_percent).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP
    )
    rate = parse_exact_decimal(item.tax_rate).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    sub = quantize_currency(qty * price * (HUNDRED - disc) / HUNDRED, currency)
    tax = quantize_currency(sub * rate / HUNDRED, currency)
    tot = quantize_currency(sub + tax, currency)
    return qty, price, disc, rate, sub, tax, tot


async def _load_po_lines(session: AsyncSession, order_id: UUID) -> list[PurchaseOrderLine]:
    return list(
        (
            await session.scalars(
                select(PurchaseOrderLine)
                .where(PurchaseOrderLine.order_id == order_id)
                .order_by(PurchaseOrderLine.line_no.asc())
            )
        ).all()
    )


async def list_orders(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    status: str | None = None,
    party_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[PurchaseOrder, list[PurchaseOrderLine]]], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "purchase.order.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(PurchaseOrder.company_id.in_(allowed_companies))
    if status:
        filters.append(PurchaseOrder.status == status)
    if party_id is not None:
        filters.append(PurchaseOrder.party_id == party_id)

    total = int((await session.scalar(select(func.count(PurchaseOrder.id)).where(*filters))) or 0)
    orders = list(
        (
            await session.scalars(
                select(PurchaseOrder)
                .where(*filters)
                .order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    if not orders:
        return [], total
    order_ids = [o.id for o in orders]
    all_lines = (
        await session.scalars(
            select(PurchaseOrderLine)
            .where(PurchaseOrderLine.order_id.in_(order_ids))
            .order_by(PurchaseOrderLine.order_id.asc(), PurchaseOrderLine.line_no.asc())
        )
    ).all()
    lines_by_order: dict[UUID, list[PurchaseOrderLine]] = {oid: [] for oid in order_ids}
    for ln in all_lines:
        lines_by_order[ln.order_id].append(ln)
    return [(o, lines_by_order[o.id]) for o in orders], total


async def get_order(
    session: AsyncSession, actor: Actor, order_id: UUID
) -> tuple[PurchaseOrder, list[PurchaseOrderLine]]:
    order = await session.get(PurchaseOrder, order_id)
    if order is None:
        await PolicyService.require(session, actor, "purchase.order.read")
        raise NotFoundError("Purchase order not found.")
    await PolicyService.require(session, actor, "purchase.order.read", company_id=order.company_id)
    return order, await _load_po_lines(session, order.id)


async def create_order(
    session: AsyncSession, actor: Actor, data: PurchaseOrderCreate
) -> tuple[PurchaseOrder, list[PurchaseOrderLine]]:
    await PolicyService.require(session, actor, "purchase.order.write", company_id=data.company_id)
    if data.idempotency_key:
        existing = await session.scalar(
            select(PurchaseOrder).where(PurchaseOrder.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            return existing, await _load_po_lines(session, existing.id)

    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    party = await session.get(Party, data.party_id)
    if party is None or not party.is_active:
        raise NotFoundError("Active vendor party not found.")

    order = PurchaseOrder(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        party_id=data.party_id,
        currency=data.currency,
        notes=data.notes,
        idempotency_key=data.idempotency_key,
    )
    session.add(order)
    await session.flush()

    subtotal = Decimal("0")
    tax_total = Decimal("0")
    lines: list[PurchaseOrderLine] = []
    for idx, ln in enumerate(data.lines, start=1):
        qty, price, disc, rate, sub, tax, tot = _compute_line(ln, order.currency)
        subtotal += sub
        tax_total += tax
        row = PurchaseOrderLine(
            tenant_id=actor.tenant_id,
            order_id=order.id,
            line_no=idx,
            product_id=ln.product_id,
            item_code=ln.item_code,
            description=ln.description,
            unit=ln.unit,
            quantity=qty,
            unit_price=price,
            discount_percent=disc,
            tax_rate=rate,
            line_subtotal=sub,
            line_tax=tax,
            line_total=tot,
        )
        session.add(row)
        lines.append(row)

    order.subtotal = quantize_currency(subtotal, order.currency)
    order.tax_total = quantize_currency(tax_total, order.currency)
    order.grand_total = quantize_currency(subtotal + tax_total, order.currency)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.order.created",
        resource_type="purchase_order",
        resource_id=order.id,
        payload={"grand_total": format(order.grand_total, "f")},
    )
    await session.commit()
    return order, lines


async def update_order(
    session: AsyncSession, actor: Actor, order_id: UUID, data: PurchaseOrderUpdate
) -> tuple[PurchaseOrder, list[PurchaseOrderLine]]:
    order = await session.scalar(
        select(PurchaseOrder).where(PurchaseOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Purchase order not found.")
    await PolicyService.require(session, actor, "purchase.order.write", company_id=order.company_id)
    if order.status != "draft":
        raise ConflictError("Only draft purchase orders can be edited.")
    if order.version != data.version:
        raise ConflictError("Purchase order was modified concurrently; reload and retry.")

    if data.notes is not None:
        order.notes = data.notes
    if data.lines is not None:
        await session.execute(
            delete(PurchaseOrderLine).where(PurchaseOrderLine.order_id == order.id)
        )
        subtotal = Decimal("0")
        tax_total = Decimal("0")
        for idx, ln in enumerate(data.lines, start=1):
            qty, price, disc, rate, sub, tax, tot = _compute_line(ln, order.currency)
            subtotal += sub
            tax_total += tax
            session.add(
                PurchaseOrderLine(
                    tenant_id=actor.tenant_id,
                    order_id=order.id,
                    line_no=idx,
                    product_id=ln.product_id,
                    item_code=ln.item_code,
                    description=ln.description,
                    unit=ln.unit,
                    quantity=qty,
                    unit_price=price,
                    discount_percent=disc,
                    tax_rate=rate,
                    line_subtotal=sub,
                    line_tax=tax,
                    line_total=tot,
                )
            )
        order.subtotal = quantize_currency(subtotal, order.currency)
        order.tax_total = quantize_currency(tax_total, order.currency)
        order.grand_total = quantize_currency(subtotal + tax_total, order.currency)

    order.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.order.updated",
        resource_type="purchase_order",
        resource_id=order.id,
        payload={"version": order.version},
    )
    await session.flush()
    lines = await _load_po_lines(session, order.id)
    await session.commit()
    return order, lines


async def confirm_order(
    session: AsyncSession, actor: Actor, order_id: UUID
) -> tuple[PurchaseOrder, list[PurchaseOrderLine]]:
    order = await session.scalar(
        select(PurchaseOrder).where(PurchaseOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Purchase order not found.")
    await PolicyService.require(session, actor, "purchase.order.write", company_id=order.company_id)
    if order.status == "confirmed":
        return order, await _load_po_lines(session, order.id)
    if order.status != "draft":
        raise ConflictError(f"Cannot confirm PO in status '{order.status}'.")

    lines = await _load_po_lines(session, order.id)
    if not lines:
        raise ConflictError("Cannot confirm an empty purchase order.")

    order.order_number = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=order.company_id, doc_type="PO"
    )
    order.status = "confirmed"
    order.confirmed_at = datetime.now(UTC)
    order.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.order.confirmed",
        resource_type="purchase_order",
        resource_id=order.id,
        payload={"order_number": order.order_number},
    )
    await session.commit()
    return order, lines


async def receive_order(
    session: AsyncSession, actor: Actor, order_id: UUID, delivery_note: str | None = None
) -> tuple[PurchaseOrder, list[PurchaseOrderLine]]:
    order = await session.scalar(
        select(PurchaseOrder).where(PurchaseOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Purchase order not found.")
    await PolicyService.require(session, actor, "purchase.order.write", company_id=order.company_id)
    if order.status == "received":
        return order, await _load_po_lines(session, order.id)
    if order.status != "confirmed":
        raise ConflictError("Only confirmed purchase orders can be marked received.")

    order.status = "received"
    order.delivery_note = delivery_note
    order.received_at = datetime.now(UTC)
    order.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.order.received",
        resource_type="purchase_order",
        resource_id=order.id,
        payload={"delivery_note": delivery_note},
    )
    await session.flush()
    lines = await _load_po_lines(session, order.id)
    await session.commit()
    return order, lines


async def cancel_order(
    session: AsyncSession, actor: Actor, order_id: UUID
) -> tuple[PurchaseOrder, list[PurchaseOrderLine]]:
    order = await session.scalar(
        select(PurchaseOrder).where(PurchaseOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Purchase order not found.")
    await PolicyService.require(session, actor, "purchase.order.write", company_id=order.company_id)
    if order.status != "draft":
        raise ConflictError("Only draft purchase orders can be cancelled.")
    order.status = "cancelled"
    order.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.order.cancelled",
        resource_type="purchase_order",
        resource_id=order.id,
    )
    await session.flush()
    lines = await _load_po_lines(session, order.id)
    await session.commit()
    return order, lines


async def _load_bill_details(
    session: AsyncSession, bill_id: UUID
) -> tuple[list[PurchaseBillLine], list[PurchasePayment]]:
    lines = list(
        (
            await session.scalars(
                select(PurchaseBillLine)
                .where(PurchaseBillLine.bill_id == bill_id)
                .order_by(PurchaseBillLine.line_no.asc())
            )
        ).all()
    )
    payments = list(
        (
            await session.scalars(
                select(PurchasePayment)
                .where(PurchasePayment.bill_id == bill_id)
                .order_by(PurchasePayment.payment_date.asc(), PurchasePayment.created_at.asc())
            )
        ).all()
    )
    return lines, payments


async def list_bills(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[PurchaseBill, list[PurchaseBillLine], list[PurchasePayment]]], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "purchase.bill.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(PurchaseBill.company_id.in_(allowed_companies))
    if status:
        filters.append(PurchaseBill.status == status)
    total = int((await session.scalar(select(func.count(PurchaseBill.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(PurchaseBill)
                .where(*filters)
                .order_by(PurchaseBill.created_at.desc(), PurchaseBill.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    if not rows:
        return [], total
    bill_ids = [b.id for b in rows]
    all_lines = (
        await session.scalars(
            select(PurchaseBillLine)
            .where(PurchaseBillLine.bill_id.in_(bill_ids))
            .order_by(PurchaseBillLine.bill_id.asc(), PurchaseBillLine.line_no.asc())
        )
    ).all()
    all_payments = (
        await session.scalars(
            select(PurchasePayment)
            .where(PurchasePayment.bill_id.in_(bill_ids))
            .order_by(PurchasePayment.payment_date.asc(), PurchasePayment.created_at.asc())
        )
    ).all()
    lines_by_bill: dict[UUID, list[PurchaseBillLine]] = {bid: [] for bid in bill_ids}
    for ln in all_lines:
        lines_by_bill[ln.bill_id].append(ln)
    pays_by_bill: dict[UUID, list[PurchasePayment]] = {bid: [] for bid in bill_ids}
    for p in all_payments:
        pays_by_bill[p.bill_id].append(p)
    return [(bill, lines_by_bill[bill.id], pays_by_bill[bill.id]) for bill in rows], total


async def get_bill(
    session: AsyncSession, actor: Actor, bill_id: UUID
) -> tuple[PurchaseBill, list[PurchaseBillLine], list[PurchasePayment]]:
    bill = await session.get(PurchaseBill, bill_id)
    if bill is None:
        await PolicyService.require(session, actor, "purchase.bill.read")
        raise NotFoundError("Vendor bill not found.")
    await PolicyService.require(session, actor, "purchase.bill.read", company_id=bill.company_id)
    lines, payments = await _load_bill_details(session, bill.id)
    return bill, lines, payments


async def create_bill(
    session: AsyncSession,
    actor: Actor,
    data: VendorBillCreate,
    *,
    source_order_id: UUID | None = None,
) -> tuple[PurchaseBill, list[PurchaseBillLine], list[PurchasePayment]]:
    await PolicyService.require(session, actor, "purchase.bill.write", company_id=data.company_id)
    if data.idempotency_key:
        existing = await session.scalar(
            select(PurchaseBill).where(PurchaseBill.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            ex_lines, ex_payments = await _load_bill_details(session, existing.id)
            return existing, ex_lines, ex_payments

    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    party = await session.get(Party, data.party_id)
    if party is None or not party.is_active:
        raise NotFoundError("Active vendor party not found.")

    bill = PurchaseBill(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        party_id=data.party_id,
        source_order_id=source_order_id,
        vendor_ref=data.vendor_ref,
        eqaime_number=data.eqaime_number,
        currency=data.currency,
        due_date=data.due_date,
        notes=data.notes,
        idempotency_key=data.idempotency_key,
    )
    session.add(bill)
    await session.flush()

    subtotal = Decimal("0")
    tax_total = Decimal("0")
    lines: list[PurchaseBillLine] = []
    for idx, ln in enumerate(data.lines, start=1):
        qty, price, disc, rate, sub, tax, tot = _compute_line(ln, bill.currency)
        subtotal += sub
        tax_total += tax
        row = PurchaseBillLine(
            tenant_id=actor.tenant_id,
            bill_id=bill.id,
            line_no=idx,
            product_id=ln.product_id,
            item_code=ln.item_code,
            description=ln.description,
            unit=ln.unit,
            quantity=qty,
            unit_price=price,
            discount_percent=disc,
            tax_rate=rate,
            line_subtotal=sub,
            line_tax=tax,
            line_total=tot,
        )
        session.add(row)
        lines.append(row)

    grand = quantize_currency(subtotal + tax_total, bill.currency)
    bill.subtotal = quantize_currency(subtotal, bill.currency)
    bill.tax_total = quantize_currency(tax_total, bill.currency)
    bill.grand_total = grand
    bill.amount_paid = Decimal("0").quantize(MONEY_SCALE)
    bill.amount_due = grand

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.bill.created",
        resource_type="purchase_bill",
        resource_id=bill.id,
        payload={"grand_total": format(grand, "f"), "currency": bill.currency},
    )
    await session.commit()
    return bill, lines, []


async def create_bill_from_order(
    session: AsyncSession, actor: Actor, order_id: UUID
) -> tuple[PurchaseBill, list[PurchaseBillLine], list[PurchasePayment]]:
    order, po_lines = await get_order(session, actor, order_id)
    if order.status not in ("confirmed", "received"):
        raise ConflictError("Only confirmed or received purchase orders can be billed.")
    data = VendorBillCreate(
        company_id=order.company_id,
        party_id=order.party_id,
        vendor_ref=order.order_number,
        currency=order.currency,
        due_date=datetime.now(UTC).date() + timedelta(days=30),
        notes=order.notes,
        idempotency_key=f"po-bill:{order.id}",
        lines=[
            PurchaseLineInput(
                product_id=ln.product_id,
                item_code=ln.item_code,
                description=ln.description,
                unit=ln.unit,
                quantity=format(ln.quantity, "f"),
                unit_price=format(ln.unit_price, "f"),
                discount_percent=format(ln.discount_percent, "f"),
                tax_rate=format(ln.tax_rate, "f"),
            )
            for ln in po_lines
        ],
    )
    return await create_bill(session, actor, data, source_order_id=order.id)


async def update_bill(
    session: AsyncSession, actor: Actor, bill_id: UUID, data: VendorBillUpdate
) -> tuple[PurchaseBill, list[PurchaseBillLine], list[PurchasePayment]]:
    company_id = await session.scalar(
        select(PurchaseBill.company_id).where(PurchaseBill.id == bill_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "purchase.bill.write")
        raise NotFoundError("Vendor bill not found.")
    await PolicyService.require(session, actor, "purchase.bill.write", company_id=company_id)

    bill = await session.scalar(
        select(PurchaseBill).where(PurchaseBill.id == bill_id).with_for_update()
    )
    if bill is None:
        raise NotFoundError("Vendor bill not found.")
    if bill.status != "draft":
        raise ConflictError("Only draft vendor bills can be edited.")
    if bill.version != data.version:
        raise ConflictError("Vendor bill was modified concurrently; reload and retry.")

    if "vendor_ref" in data.model_fields_set:
        bill.vendor_ref = data.vendor_ref
    if "eqaime_number" in data.model_fields_set:
        bill.eqaime_number = data.eqaime_number
    if "due_date" in data.model_fields_set:
        bill.due_date = data.due_date
    if "notes" in data.model_fields_set:
        bill.notes = data.notes

    if data.lines is not None:
        await session.execute(delete(PurchaseBillLine).where(PurchaseBillLine.bill_id == bill.id))
        subtotal = Decimal("0")
        tax_total = Decimal("0")
        for idx, ln in enumerate(data.lines, start=1):
            qty, price, disc, rate, sub, tax, tot = _compute_line(ln, bill.currency)
            subtotal += sub
            tax_total += tax
            session.add(
                PurchaseBillLine(
                    tenant_id=actor.tenant_id,
                    bill_id=bill.id,
                    line_no=idx,
                    product_id=ln.product_id,
                    item_code=ln.item_code,
                    description=ln.description,
                    unit=ln.unit,
                    quantity=qty,
                    unit_price=price,
                    discount_percent=disc,
                    tax_rate=rate,
                    line_subtotal=sub,
                    line_tax=tax,
                    line_total=tot,
                )
            )
        grand = quantize_currency(subtotal + tax_total, bill.currency)
        bill.subtotal = quantize_currency(subtotal, bill.currency)
        bill.tax_total = quantize_currency(tax_total, bill.currency)
        bill.grand_total = grand
        bill.amount_due = grand

    bill.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.bill.updated",
        resource_type="purchase_bill",
        resource_id=bill.id,
        payload={"version": bill.version},
    )
    await session.flush()
    lines, payments = await _load_bill_details(session, bill.id)
    await session.commit()
    return bill, lines, payments


async def void_bill(
    session: AsyncSession, actor: Actor, bill_id: UUID
) -> tuple[PurchaseBill, list[PurchaseBillLine], list[PurchasePayment]]:
    company_id = await session.scalar(
        select(PurchaseBill.company_id).where(PurchaseBill.id == bill_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "purchase.bill.write")
        raise NotFoundError("Vendor bill not found.")
    await PolicyService.require(session, actor, "purchase.bill.write", company_id=company_id)

    bill = await session.scalar(
        select(PurchaseBill).where(PurchaseBill.id == bill_id).with_for_update()
    )
    if bill is None:
        raise NotFoundError("Vendor bill not found.")
    if bill.status == "void":
        lines, payments = await _load_bill_details(session, bill.id)
        return bill, lines, payments
    if bill.status != "draft":
        raise ConflictError("Only draft vendor bills can be voided.")

    bill.status = "void"
    bill.amount_due = Decimal("0").quantize(MONEY_SCALE)
    bill.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.bill.voided",
        resource_type="purchase_bill",
        resource_id=bill.id,
    )
    await session.flush()
    lines, payments = await _load_bill_details(session, bill.id)
    await session.commit()
    return bill, lines, payments


async def post_bill(
    session: AsyncSession, actor: Actor, bill_id: UUID
) -> tuple[PurchaseBill, list[PurchaseBillLine], list[PurchasePayment]]:
    company_id = await session.scalar(
        select(PurchaseBill.company_id).where(PurchaseBill.id == bill_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "purchase.bill.write")
        raise NotFoundError("Vendor bill not found.")
    await PolicyService.require(session, actor, "purchase.bill.write", company_id=company_id)

    bill = await session.scalar(
        select(PurchaseBill).where(PurchaseBill.id == bill_id).with_for_update()
    )
    if bill is None:
        raise NotFoundError("Vendor bill not found.")
    if bill.status == "posted":
        lines, payments = await _load_bill_details(session, bill.id)
        return bill, lines, payments
    if bill.status != "draft":
        raise ConflictError(f"Cannot post bill in status '{bill.status}'.")

    lines, payments = await _load_bill_details(session, bill.id)
    if not lines:
        raise ConflictError("Cannot post an empty vendor bill.")
    bill.bill_number = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=bill.company_id, doc_type="BILL"
    )
    bill.bill_date = datetime.now(UTC).date()
    bill.status = "paid" if bill.grand_total == Decimal("0") else "posted"
    bill.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.bill.posted",
        resource_type="purchase_bill",
        resource_id=bill.id,
        payload={"bill_number": bill.bill_number},
    )
    await session.flush()
    await emit_hook(
        "purchase.bill.posted",
        session,
        actor,
        {
            "company_id": bill.company_id,
            "bill_id": bill.id,
            "party_id": bill.party_id,
            "bill_number": bill.bill_number,
            "bill_date": bill.bill_date,
            "currency": bill.currency,
            "subtotal": bill.subtotal,
            "tax_total": bill.tax_total,
            "grand_total": bill.grand_total,
        },
    )
    await session.commit()
    return bill, lines, payments


async def record_supplier_payment(
    session: AsyncSession, actor: Actor, bill_id: UUID, data: SupplierPaymentCreate
) -> tuple[PurchaseBill, PurchasePayment]:
    company_id = await session.scalar(
        select(PurchaseBill.company_id).where(PurchaseBill.id == bill_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "purchase.payment.write")
        raise NotFoundError("Vendor bill not found.")
    await PolicyService.require(session, actor, "purchase.payment.write", company_id=company_id)

    bill = await session.scalar(
        select(PurchaseBill).where(PurchaseBill.id == bill_id).with_for_update()
    )
    if bill is None:
        raise NotFoundError("Vendor bill not found.")
    if data.idempotency_key:
        existing = await session.scalar(
            select(PurchasePayment).where(PurchasePayment.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            if existing.bill_id != bill.id:
                raise ConflictError("Idempotency key was already used for a different vendor bill.")
            return bill, existing

    if bill.status not in ("posted", "partially_paid"):
        raise ConflictError(f"Cannot pay bill in status '{bill.status}'.")

    amount = quantize_currency(parse_exact_decimal(data.amount), bill.currency)
    if amount > bill.amount_due:
        raise ConflictError(
            f"Payment ({format(amount, 'f')}) exceeds remaining bill balance "
            f"({format(bill.amount_due, 'f')})."
        )

    vat_dep = quantize_currency(parse_exact_decimal(data.vat_deposit_amount), bill.currency)
    if data.principal_amount is not None:
        principal = quantize_currency(parse_exact_decimal(data.principal_amount), bill.currency)
        if quantize_currency(principal + vat_dep, bill.currency) != amount:
            raise ConflictError(
                "principal_amount + vat_deposit_amount must equal total payment amount."
            )
    else:
        if vat_dep > amount:
            raise ConflictError("vat_deposit_amount cannot exceed payment amount.")
        principal = quantize_currency(amount - vat_dep, bill.currency)

    payment = PurchasePayment(
        tenant_id=actor.tenant_id,
        company_id=bill.company_id,
        bill_id=bill.id,
        payment_date=data.payment_date,
        amount=amount,
        principal_amount=principal,
        vat_deposit_amount=vat_dep,
        currency=bill.currency,
        method=data.method,
        reference=data.reference,
        notes=data.notes,
        idempotency_key=data.idempotency_key,
    )
    session.add(payment)
    await session.flush()

    bill.amount_paid = quantize_currency(bill.amount_paid + amount, bill.currency)
    bill.amount_due = max(
        Decimal("0").quantize(MONEY_SCALE),
        quantize_currency(bill.amount_due - amount, bill.currency),
    )
    bill.status = "paid" if bill.amount_due == Decimal("0") else "partially_paid"
    bill.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="purchase.payment.recorded",
        resource_type="purchase_payment",
        resource_id=payment.id,
        payload={"bill_id": str(bill.id), "amount": format(amount, "f")},
    )
    await session.flush()
    await emit_hook(
        "purchase.payment.recorded",
        session,
        actor,
        {
            "company_id": bill.company_id,
            "bill_id": bill.id,
            "payment_id": payment.id,
            "party_id": bill.party_id,
            "bill_number": bill.bill_number,
            "bill_date": bill.bill_date,
            "payment_date": payment.payment_date,
            "currency": payment.currency,
            "amount": payment.amount,
            "method": payment.method,
        },
    )
    await session.commit()
    return bill, payment


async def payables_aging(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    as_of: date | None = None,
) -> list[VendorAgingRow]:
    """Historical Accounts Payable (AP) aging buckets as of ``as_of``."""
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "purchase.bill.read", company_id=company_id
    )
    today = as_of or datetime.now(UTC).date()
    zero = Decimal("0").quantize(MONEY_SCALE)

    filters: list[ColumnElement[bool]] = [
        PurchaseBill.status.in_(("posted", "partially_paid", "paid")),
        PurchaseBill.bill_date.is_not(None),
        PurchaseBill.bill_date <= today,
    ]
    if allowed_companies is not None:
        filters.append(PurchaseBill.company_id.in_(allowed_companies))

    bills = list((await session.scalars(select(PurchaseBill).where(*filters))).all())
    if not bills:
        return []
    bill_ids = [b.id for b in bills]
    pay_rows = (
        await session.execute(
            select(PurchasePayment.bill_id, func.coalesce(func.sum(PurchasePayment.amount), 0))
            .where(
                PurchasePayment.bill_id.in_(bill_ids),
                PurchasePayment.payment_date <= today,
            )
            .group_by(PurchasePayment.bill_id)
        )
    ).all()
    paid_as_of = {bid: Decimal(str(tot)).quantize(MONEY_SCALE) for bid, tot in pay_rows}

    buckets: dict[tuple[UUID, str], list[Decimal]] = {}
    for bill in bills:
        paid = paid_as_of.get(bill.id, zero)
        due = max(zero, quantize_currency(bill.grand_total - paid, bill.currency))
        if due <= zero:
            continue
        key = (bill.party_id, bill.currency)
        b = buckets.setdefault(key, [zero, zero, zero, zero])
        days_over = (today - bill.due_date).days if bill.due_date is not None else 0
        if days_over <= 0:
            b[0] = quantize_currency(b[0] + due, bill.currency)
        elif days_over <= 30:
            b[1] = quantize_currency(b[1] + due, bill.currency)
        elif days_over <= 60:
            b[2] = quantize_currency(b[2] + due, bill.currency)
        else:
            b[3] = quantize_currency(b[3] + due, bill.currency)

    out = [
        VendorAgingRow(
            party_id=pid,
            currency=cur,
            current_due=vals[0],
            days_1_30=vals[1],
            days_31_60=vals[2],
            days_61_plus=vals[3],
            total_due=quantize_currency(sum(vals, zero), cur),
        )
        for (pid, cur), vals in buckets.items()
    ]
    out.sort(key=lambda r: (r.currency, -r.total_due, str(r.party_id)))
    return out
