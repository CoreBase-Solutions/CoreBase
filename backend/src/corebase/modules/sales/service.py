"""Sales domain services: price lists, quotations, and sales orders."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company, Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.sales.models import (
    SalesOrder,
    SalesOrderLine,
    SalesPrice,
    SalesQuotation,
    SalesQuotationLine,
)
from corebase.modules.sales.schemas import (
    OrderCreate,
    OrderUpdate,
    PriceCreate,
    QuotationCreate,
    QuotationUpdate,
    SalesLineInput,
)

MAX_PAGE_LIMIT = 100
HUNDRED = Decimal("100")


def _compute_line(
    item: SalesLineInput,
    currency: str = "AZN",
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]:
    qty = parse_exact_decimal(item.quantity).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    price = parse_exact_decimal(item.unit_price).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    disc = parse_exact_decimal(item.discount_percent).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP
    )
    tax_rate = parse_exact_decimal(item.tax_rate).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    line_sub = quantize_currency(qty * price * (HUNDRED - disc) / HUNDRED, currency)
    line_tax = quantize_currency(line_sub * tax_rate / HUNDRED, currency)
    line_total = quantize_currency(line_sub + line_tax, currency)
    return qty, price, disc, tax_rate, line_sub, line_tax, line_total


async def lookup_price(
    session: AsyncSession,
    actor: Actor,
    *,
    party_id: UUID,
    item_code: str,
    currency: str = "AZN",
) -> SalesPrice | None:
    await PolicyService.require(session, actor, "sales.price.read")
    return await session.scalar(
        select(SalesPrice).where(
            SalesPrice.party_id == party_id,
            SalesPrice.item_code == item_code.strip().upper(),
            SalesPrice.currency == currency.strip().upper(),
            SalesPrice.is_active.is_(True),
        )
    )


async def list_prices(
    session: AsyncSession,
    actor: Actor,
    *,
    party_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[SalesPrice], int]:
    await PolicyService.require(session, actor, "sales.price.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = [SalesPrice.is_active.is_(True)]
    if party_id is not None:
        filters.append(SalesPrice.party_id == party_id)
    total = int((await session.scalar(select(func.count(SalesPrice.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(SalesPrice)
                .where(*filters)
                .order_by(SalesPrice.item_code.asc(), SalesPrice.id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_price(session: AsyncSession, actor: Actor, data: PriceCreate) -> SalesPrice:
    await PolicyService.require(session, actor, "sales.price.write")
    party = await session.get(Party, data.party_id)
    if party is None or not party.is_active:
        raise NotFoundError("Active customer party not found.")
    price = SalesPrice(
        tenant_id=actor.tenant_id,
        party_id=data.party_id,
        item_code=data.item_code.upper(),
        description=data.description,
        unit=data.unit.upper(),
        currency=data.currency,
        unit_price=parse_exact_decimal(data.unit_price).quantize(
            MONEY_SCALE, rounding=ROUND_HALF_UP
        ),
    )
    session.add(price)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            f"Active price for '{price.item_code}' ({price.currency}) already exists."
        ) from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="sales.price.created",
        resource_type="sales_price",
        resource_id=price.id,
        payload={"item_code": price.item_code, "unit_price": format(price.unit_price, "f")},
    )
    await session.commit()
    return price


async def archive_price(session: AsyncSession, actor: Actor, price_id: UUID) -> SalesPrice:
    await PolicyService.require(session, actor, "sales.price.write")
    price = await session.scalar(
        select(SalesPrice).where(SalesPrice.id == price_id).with_for_update()
    )
    if price is None:
        raise NotFoundError("Price record not found.")
    if price.is_active:
        price.is_active = False
        price.version += 1
        AuditService.record(
            session,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="sales.price.archived",
            resource_type="sales_price",
            resource_id=price.id,
        )
        await session.commit()
    return price


async def _load_quote_lines(session: AsyncSession, quotation_id: UUID) -> list[SalesQuotationLine]:
    return list(
        (
            await session.scalars(
                select(SalesQuotationLine)
                .where(SalesQuotationLine.quotation_id == quotation_id)
                .order_by(SalesQuotationLine.line_no.asc())
            )
        ).all()
    )


async def list_quotations(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    status: str | None = None,
    party_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[SalesQuotation, list[SalesQuotationLine]]], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "sales.quote.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(SalesQuotation.company_id.in_(allowed_companies))
    if status:
        filters.append(SalesQuotation.status == status)
    if party_id is not None:
        filters.append(SalesQuotation.party_id == party_id)

    total = int((await session.scalar(select(func.count(SalesQuotation.id)).where(*filters))) or 0)
    quotes = list(
        (
            await session.scalars(
                select(SalesQuotation)
                .where(*filters)
                .order_by(SalesQuotation.created_at.desc(), SalesQuotation.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    if not quotes:
        return [], total
    q_ids = [q.id for q in quotes]
    all_q_lines = (
        await session.scalars(
            select(SalesQuotationLine)
            .where(SalesQuotationLine.quotation_id.in_(q_ids))
            .order_by(SalesQuotationLine.quotation_id.asc(), SalesQuotationLine.line_no.asc())
        )
    ).all()
    lines_by_q: dict[UUID, list[SalesQuotationLine]] = {qid: [] for qid in q_ids}
    for ln in all_q_lines:
        lines_by_q[ln.quotation_id].append(ln)
    return [(q, lines_by_q[q.id]) for q in quotes], total


async def get_quotation(
    session: AsyncSession, actor: Actor, quotation_id: UUID
) -> tuple[SalesQuotation, list[SalesQuotationLine]]:
    quote = await session.get(SalesQuotation, quotation_id)
    if quote is None:
        await PolicyService.require(session, actor, "sales.quote.read")
        raise NotFoundError("Quotation not found.")
    await PolicyService.require(session, actor, "sales.quote.read", company_id=quote.company_id)
    return quote, await _load_quote_lines(session, quote.id)


async def create_quotation(
    session: AsyncSession, actor: Actor, data: QuotationCreate
) -> tuple[SalesQuotation, list[SalesQuotationLine]]:
    await PolicyService.require(session, actor, "sales.quote.write", company_id=data.company_id)

    if data.idempotency_key:
        existing = await session.scalar(
            select(SalesQuotation).where(SalesQuotation.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            return existing, await _load_quote_lines(session, existing.id)

    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    party = await session.get(Party, data.party_id)
    if party is None or not party.is_active:
        raise NotFoundError("Active customer party not found.")

    ref = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=data.company_id, doc_type="QT"
    )
    quote = SalesQuotation(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        party_id=data.party_id,
        reference=ref,
        currency=data.currency,
        valid_until=data.valid_until,
        notes=data.notes,
        idempotency_key=data.idempotency_key,
    )
    session.add(quote)
    await session.flush()

    subtotal = Decimal("0")
    tax_total = Decimal("0")
    lines: list[SalesQuotationLine] = []
    for idx, line_in in enumerate(data.lines, start=1):
        qty, price, disc, rate, l_sub, l_tax, l_tot = _compute_line(line_in, quote.currency)
        subtotal += l_sub
        tax_total += l_tax
        row = SalesQuotationLine(
            tenant_id=actor.tenant_id,
            quotation_id=quote.id,
            line_no=idx,
            product_id=line_in.product_id,
            item_code=line_in.item_code,
            description=line_in.description,
            unit=line_in.unit,
            quantity=qty,
            unit_price=price,
            discount_percent=disc,
            tax_rate=rate,
            line_subtotal=l_sub,
            line_tax=l_tax,
            line_total=l_tot,
        )
        session.add(row)
        lines.append(row)

    quote.subtotal = quantize_currency(subtotal, quote.currency)
    quote.tax_total = quantize_currency(tax_total, quote.currency)
    quote.grand_total = quantize_currency(subtotal + tax_total, quote.currency)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="sales.quotation.created",
        resource_type="sales_quotation",
        resource_id=quote.id,
        payload={"reference": quote.reference, "grand_total": format(quote.grand_total, "f")},
    )
    await session.commit()
    return quote, lines


async def update_quotation(
    session: AsyncSession, actor: Actor, quotation_id: UUID, data: QuotationUpdate
) -> tuple[SalesQuotation, list[SalesQuotationLine]]:
    quote = await session.scalar(
        select(SalesQuotation).where(SalesQuotation.id == quotation_id).with_for_update()
    )
    if quote is None:
        raise NotFoundError("Quotation not found.")
    await PolicyService.require(session, actor, "sales.quote.write", company_id=quote.company_id)

    if quote.status != "open":
        raise ConflictError(f"Cannot edit quotation in status '{quote.status}'.")
    if quote.version != data.version:
        raise ConflictError("Quotation was modified concurrently; reload and retry.")

    if data.party_id is not None:
        party = await session.get(Party, data.party_id)
        if party is None or not party.is_active:
            raise NotFoundError("Active customer party not found.")
        quote.party_id = data.party_id
    if data.currency is not None:
        quote.currency = data.currency
    if data.valid_until is not None:
        quote.valid_until = data.valid_until
    if data.notes is not None:
        quote.notes = data.notes

    if data.lines is not None:
        await session.execute(
            delete(SalesQuotationLine).where(SalesQuotationLine.quotation_id == quote.id)
        )
        subtotal = Decimal("0")
        tax_total = Decimal("0")
        for idx, line_in in enumerate(data.lines, start=1):
            qty, price, disc, rate, l_sub, l_tax, l_tot = _compute_line(line_in, quote.currency)
            subtotal += l_sub
            tax_total += l_tax
            session.add(
                SalesQuotationLine(
                    tenant_id=actor.tenant_id,
                    quotation_id=quote.id,
                    line_no=idx,
                    product_id=line_in.product_id,
                    item_code=line_in.item_code,
                    description=line_in.description,
                    unit=line_in.unit,
                    quantity=qty,
                    unit_price=price,
                    discount_percent=disc,
                    tax_rate=rate,
                    line_subtotal=l_sub,
                    line_tax=l_tax,
                    line_total=l_tot,
                )
            )
        quote.subtotal = quantize_currency(subtotal, quote.currency)
        quote.tax_total = quantize_currency(tax_total, quote.currency)
        quote.grand_total = quantize_currency(subtotal + tax_total, quote.currency)

    quote.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="sales.quotation.updated",
        resource_type="sales_quotation",
        resource_id=quote.id,
        payload={"version": quote.version, "grand_total": format(quote.grand_total, "f")},
    )
    await session.flush()
    lines = await _load_quote_lines(session, quote.id)
    await session.commit()
    return quote, lines


async def convert_quotation_to_order(
    session: AsyncSession, actor: Actor, quotation_id: UUID
) -> tuple[SalesOrder, list[SalesOrderLine]]:
    quote = await session.scalar(
        select(SalesQuotation).where(SalesQuotation.id == quotation_id).with_for_update()
    )
    if quote is None:
        raise NotFoundError("Quotation not found.")
    await PolicyService.require(session, actor, "sales.quote.write", company_id=quote.company_id)
    await PolicyService.require(session, actor, "sales.order.write", company_id=quote.company_id)

    # Idempotent: if already converted, return the linked sales order
    existing_order = await session.scalar(
        select(SalesOrder).where(SalesOrder.source_quotation_id == quote.id)
    )
    if existing_order is not None:
        return existing_order, await _load_order_lines(session, existing_order.id)

    if quote.status != "open":
        raise ConflictError(f"Cannot convert quotation in status '{quote.status}'.")

    q_lines = await _load_quote_lines(session, quote.id)
    order = SalesOrder(
        tenant_id=actor.tenant_id,
        company_id=quote.company_id,
        party_id=quote.party_id,
        source_quotation_id=quote.id,
        currency=quote.currency,
        notes=quote.notes,
        subtotal=quote.subtotal,
        tax_total=quote.tax_total,
        grand_total=quote.grand_total,
    )
    session.add(order)
    await session.flush()

    order_lines: list[SalesOrderLine] = []
    for ql in q_lines:
        ol = SalesOrderLine(
            tenant_id=actor.tenant_id,
            order_id=order.id,
            line_no=ql.line_no,
            product_id=ql.product_id,
            item_code=ql.item_code,
            description=ql.description,
            unit=ql.unit,
            quantity=ql.quantity,
            unit_price=ql.unit_price,
            discount_percent=ql.discount_percent,
            tax_rate=ql.tax_rate,
            line_subtotal=ql.line_subtotal,
            line_tax=ql.line_tax,
            line_total=ql.line_total,
        )
        session.add(ol)
        order_lines.append(ol)

    quote.status = "converted"
    quote.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="sales.quotation.converted",
        resource_type="sales_order",
        resource_id=order.id,
        payload={"quotation_id": str(quote.id)},
    )
    await session.commit()
    return order, order_lines


async def _load_order_lines(session: AsyncSession, order_id: UUID) -> list[SalesOrderLine]:
    return list(
        (
            await session.scalars(
                select(SalesOrderLine)
                .where(SalesOrderLine.order_id == order_id)
                .order_by(SalesOrderLine.line_no.asc())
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
) -> tuple[list[tuple[SalesOrder, list[SalesOrderLine]]], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "sales.order.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(SalesOrder.company_id.in_(allowed_companies))
    if status:
        filters.append(SalesOrder.status == status)
    if party_id is not None:
        filters.append(SalesOrder.party_id == party_id)

    total = int((await session.scalar(select(func.count(SalesOrder.id)).where(*filters))) or 0)
    orders = list(
        (
            await session.scalars(
                select(SalesOrder)
                .where(*filters)
                .order_by(SalesOrder.created_at.desc(), SalesOrder.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    if not orders:
        return [], total
    o_ids = [o.id for o in orders]
    all_o_lines = (
        await session.scalars(
            select(SalesOrderLine)
            .where(SalesOrderLine.order_id.in_(o_ids))
            .order_by(SalesOrderLine.order_id.asc(), SalesOrderLine.line_no.asc())
        )
    ).all()
    lines_by_o: dict[UUID, list[SalesOrderLine]] = {oid: [] for oid in o_ids}
    for ln in all_o_lines:
        lines_by_o[ln.order_id].append(ln)
    return [(o, lines_by_o[o.id]) for o in orders], total


async def get_order(
    session: AsyncSession, actor: Actor, order_id: UUID
) -> tuple[SalesOrder, list[SalesOrderLine]]:
    order = await session.get(SalesOrder, order_id)
    if order is None:
        await PolicyService.require(session, actor, "sales.order.read")
        raise NotFoundError("Sales order not found.")
    await PolicyService.require(session, actor, "sales.order.read", company_id=order.company_id)
    return order, await _load_order_lines(session, order.id)


async def create_order(
    session: AsyncSession, actor: Actor, data: OrderCreate
) -> tuple[SalesOrder, list[SalesOrderLine]]:
    await PolicyService.require(session, actor, "sales.order.write", company_id=data.company_id)
    if data.idempotency_key:
        existing = await session.scalar(
            select(SalesOrder).where(SalesOrder.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            return existing, await _load_order_lines(session, existing.id)

    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    party = await session.get(Party, data.party_id)
    if party is None or not party.is_active:
        raise NotFoundError("Active customer party not found.")

    order = SalesOrder(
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
    lines: list[SalesOrderLine] = []
    for idx, line_in in enumerate(data.lines, start=1):
        qty, price, disc, rate, l_sub, l_tax, l_tot = _compute_line(line_in, order.currency)
        subtotal += l_sub
        tax_total += l_tax
        row = SalesOrderLine(
            tenant_id=actor.tenant_id,
            order_id=order.id,
            line_no=idx,
            product_id=line_in.product_id,
            item_code=line_in.item_code,
            description=line_in.description,
            unit=line_in.unit,
            quantity=qty,
            unit_price=price,
            discount_percent=disc,
            tax_rate=rate,
            line_subtotal=l_sub,
            line_tax=l_tax,
            line_total=l_tot,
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
        action="sales.order.created",
        resource_type="sales_order",
        resource_id=order.id,
        payload={"grand_total": format(order.grand_total, "f")},
    )
    await session.commit()
    return order, lines


async def update_order(
    session: AsyncSession, actor: Actor, order_id: UUID, data: OrderUpdate
) -> tuple[SalesOrder, list[SalesOrderLine]]:
    order = await session.scalar(
        select(SalesOrder).where(SalesOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Sales order not found.")
    await PolicyService.require(session, actor, "sales.order.write", company_id=order.company_id)

    if order.status != "draft":
        raise ConflictError(f"Only draft orders can be edited (current: '{order.status}').")
    if order.version != data.version:
        raise ConflictError("Sales order was modified concurrently; reload and retry.")

    if data.notes is not None:
        order.notes = data.notes
    if data.lines is not None:
        await session.execute(delete(SalesOrderLine).where(SalesOrderLine.order_id == order.id))
        subtotal = Decimal("0")
        tax_total = Decimal("0")
        for idx, line_in in enumerate(data.lines, start=1):
            qty, price, disc, rate, l_sub, l_tax, l_tot = _compute_line(line_in, order.currency)
            subtotal += l_sub
            tax_total += l_tax
            session.add(
                SalesOrderLine(
                    tenant_id=actor.tenant_id,
                    order_id=order.id,
                    line_no=idx,
                    product_id=line_in.product_id,
                    item_code=line_in.item_code,
                    description=line_in.description,
                    unit=line_in.unit,
                    quantity=qty,
                    unit_price=price,
                    discount_percent=disc,
                    tax_rate=rate,
                    line_subtotal=l_sub,
                    line_tax=l_tax,
                    line_total=l_tot,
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
        action="sales.order.updated",
        resource_type="sales_order",
        resource_id=order.id,
        payload={"version": order.version},
    )
    await session.flush()
    lines = await _load_order_lines(session, order.id)
    await session.commit()
    return order, lines


async def confirm_order(
    session: AsyncSession, actor: Actor, order_id: UUID
) -> tuple[SalesOrder, list[SalesOrderLine]]:
    order = await session.scalar(
        select(SalesOrder).where(SalesOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Sales order not found.")
    await PolicyService.require(session, actor, "sales.order.write", company_id=order.company_id)

    if order.status == "confirmed":
        return order, await _load_order_lines(session, order.id)
    if order.status != "draft":
        raise ConflictError(f"Cannot confirm order in status '{order.status}'.")

    lines = await _load_order_lines(session, order.id)
    if not lines:
        raise ConflictError("Cannot confirm an order with no lines.")

    order.order_number = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=order.company_id, doc_type="SO"
    )
    order.status = "confirmed"
    order.confirmed_at = datetime.now(UTC)
    order.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="sales.order.confirmed",
        resource_type="sales_order",
        resource_id=order.id,
        payload={"order_number": order.order_number},
    )
    await session.commit()
    return order, lines


async def deliver_order(
    session: AsyncSession, actor: Actor, order_id: UUID
) -> tuple[SalesOrder, list[SalesOrderLine]]:
    order = await session.scalar(
        select(SalesOrder).where(SalesOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Sales order not found.")
    await PolicyService.require(session, actor, "sales.order.write", company_id=order.company_id)

    if order.status == "delivered":
        return order, await _load_order_lines(session, order.id)
    if order.status != "confirmed":
        raise ConflictError("Only confirmed orders can be marked delivered.")

    order.status = "delivered"
    order.delivered_at = datetime.now(UTC)
    order.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="sales.order.delivered",
        resource_type="sales_order",
        resource_id=order.id,
    )
    await session.flush()
    lines = await _load_order_lines(session, order.id)
    await session.commit()
    return order, lines


async def cancel_order(
    session: AsyncSession, actor: Actor, order_id: UUID
) -> tuple[SalesOrder, list[SalesOrderLine]]:
    order = await session.scalar(
        select(SalesOrder).where(SalesOrder.id == order_id).with_for_update()
    )
    if order is None:
        raise NotFoundError("Sales order not found.")
    await PolicyService.require(session, actor, "sales.order.write", company_id=order.company_id)

    if order.status != "draft":
        raise ConflictError("Only draft orders can be cancelled.")

    order.status = "cancelled"
    order.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="sales.order.cancelled",
        resource_type="sales_order",
        resource_id=order.id,
    )
    await session.flush()
    lines = await _load_order_lines(session, order.id)
    await session.commit()
    return order, lines
