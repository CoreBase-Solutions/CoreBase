"""Inventory domain services: catalog, warehouses, AVCO/FIFO costing & append-only ledger."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.hooks import emit_hook
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.inventory.models import (
    FifoLayer,
    Product,
    ProductCategory,
    ReorderPoint,
    StockBalance,
    StockDocument,
    StockLedgerEntry,
    Warehouse,
)
from corebase.modules.inventory.schemas import (
    InventoryValuationOut,
    InventoryValuationRow,
    ProductCategoryCreate,
    ProductCreate,
    ProductUpdate,
    ReorderPointUpsert,
    StockBalanceOut,
    StockCountRequest,
    StockMoveRequest,
    StockReservationRequest,
    StockTransferRequest,
    WarehouseCreate,
)

MAX_PAGE_LIMIT = 100
ZERO = Decimal("0").quantize(MONEY_SCALE)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_categories(session: AsyncSession, actor: Actor) -> list[ProductCategory]:
    await PolicyService.require(session, actor, "inventory.product.read")
    return list(
        (
            await session.scalars(
                select(ProductCategory)
                .where(ProductCategory.is_active.is_(True))
                .order_by(ProductCategory.code.asc())
            )
        ).all()
    )


async def create_category(
    session: AsyncSession, actor: Actor, data: ProductCategoryCreate
) -> ProductCategory:
    await PolicyService.require(session, actor, "inventory.product.write")
    if data.parent_id is not None and await session.get(ProductCategory, data.parent_id) is None:
        raise NotFoundError("Parent product category not found.")
    cat = ProductCategory(
        tenant_id=actor.tenant_id,
        code=data.code.upper(),
        name=data.name,
        parent_id=data.parent_id,
    )
    session.add(cat)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Product category code '{cat.code}' already exists.") from exc
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.category.created",
        resource_type="product_category",
        resource_id=cat.id,
        payload={"code": cat.code, "name": cat.name},
    )
    await session.commit()
    return cat


async def list_products(
    session: AsyncSession,
    actor: Actor,
    *,
    search: str | None = None,
    include_inactive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Product], int]:
    await PolicyService.require(session, actor, "inventory.product.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if not include_inactive:
        filters.append(Product.is_active.is_(True))
    if search and search.strip():
        pat = f"%{_escape_like(search.strip())}%"
        filters.append(
            or_(
                Product.sku.ilike(pat, escape="\\"),
                Product.name.ilike(pat, escape="\\"),
                Product.barcode.ilike(pat, escape="\\"),
            )
        )
    total = int((await session.scalar(select(func.count(Product.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(Product)
                .where(*filters)
                .order_by(Product.sku.asc(), Product.id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_product(session: AsyncSession, actor: Actor, data: ProductCreate) -> Product:
    await PolicyService.require(session, actor, "inventory.product.write")
    if (
        data.category_id is not None
        and await session.get(ProductCategory, data.category_id) is None
    ):
        raise NotFoundError("Product category not found.")
    product = Product(
        tenant_id=actor.tenant_id,
        sku=data.sku.upper(),
        name=data.name,
        unit=data.unit.upper(),
        product_type=data.product_type,
        category_id=data.category_id,
        barcode=data.barcode.strip() if data.barcode and data.barcode.strip() else None,
        valuation_method=data.valuation_method,
        income_account_id=data.income_account_id,
        expense_account_id=data.expense_account_id,
        inventory_account_id=data.inventory_account_id,
    )
    session.add(product)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            f"Product SKU '{product.sku}' or barcode '{product.barcode}' already exists."
        ) from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.product.created",
        resource_type="product",
        resource_id=product.id,
        payload={
            "sku": product.sku,
            "unit": product.unit,
            "product_type": product.product_type,
            "valuation_method": product.valuation_method,
        },
    )
    await session.commit()
    return product


async def update_product(
    session: AsyncSession, actor: Actor, product_id: UUID, data: ProductUpdate
) -> Product:
    await PolicyService.require(session, actor, "inventory.product.write")
    product = await session.scalar(
        select(Product).where(Product.id == product_id).with_for_update()
    )
    if product is None:
        raise NotFoundError("Product not found.")
    if product.version != data.version:
        raise ConflictError("Product was modified concurrently; reload and retry.")
    if "name" in data.model_fields_set and data.name is not None:
        product.name = data.name
    if "product_type" in data.model_fields_set and data.product_type is not None:
        product.product_type = data.product_type
    if "category_id" in data.model_fields_set:
        if (
            data.category_id is not None
            and await session.get(ProductCategory, data.category_id) is None
        ):
            raise NotFoundError("Product category not found.")
        product.category_id = data.category_id
    if "barcode" in data.model_fields_set:
        product.barcode = data.barcode.strip() if data.barcode and data.barcode.strip() else None
    if "valuation_method" in data.model_fields_set and data.valuation_method is not None:
        product.valuation_method = data.valuation_method
    if "income_account_id" in data.model_fields_set:
        product.income_account_id = data.income_account_id
    if "expense_account_id" in data.model_fields_set:
        product.expense_account_id = data.expense_account_id
    if "inventory_account_id" in data.model_fields_set:
        product.inventory_account_id = data.inventory_account_id
    if "is_active" in data.model_fields_set and data.is_active is not None:
        product.is_active = data.is_active
    product.version += 1
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Product barcode already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.product.updated",
        resource_type="product",
        resource_id=product.id,
        payload={"version": product.version},
    )
    await session.commit()
    return product


async def list_warehouses(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[Warehouse]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "inventory.stock.read", company_id=company_id
    )
    stmt = select(Warehouse)
    if allowed_companies is not None:
        stmt = stmt.where(Warehouse.company_id.in_(allowed_companies))
    return list((await session.scalars(stmt.order_by(Warehouse.code.asc()))).all())


async def create_warehouse(session: AsyncSession, actor: Actor, data: WarehouseCreate) -> Warehouse:
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=data.company_id)
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    wh = Warehouse(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        name=data.name,
    )
    session.add(wh)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Warehouse code '{wh.code}' already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.warehouse.created",
        resource_type="warehouse",
        resource_id=wh.id,
        payload={"code": wh.code, "company_id": str(wh.company_id)},
    )
    await session.commit()
    return wh


async def _lock_balance(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    warehouse_id: UUID,
    product_id: UUID,
) -> StockBalance:
    stmt = (
        pg_insert(StockBalance)
        .values(
            tenant_id=tenant_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            quantity_on_hand=ZERO,
            total_value=ZERO,
            avg_unit_cost=ZERO,
            movement_count=0,
        )
        .on_conflict_do_nothing(index_elements=["tenant_id", "warehouse_id", "product_id"])
    )
    await session.execute(stmt)
    bal = await session.scalar(
        select(StockBalance)
        .where(
            StockBalance.tenant_id == tenant_id,
            StockBalance.warehouse_id == warehouse_id,
            StockBalance.product_id == product_id,
        )
        .with_for_update()
    )
    if bal is None:
        raise NotFoundError("Stock balance row could not be locked.")
    return bal


async def _load_doc_entries(session: AsyncSession, doc_id: UUID) -> list[StockLedgerEntry]:
    return list(
        (
            await session.scalars(
                select(StockLedgerEntry)
                .where(StockLedgerEntry.document_id == doc_id)
                .order_by(StockLedgerEntry.created_at.asc(), StockLedgerEntry.id.asc())
            )
        ).all()
    )


async def _consume_fifo_layers(
    session: AsyncSession,
    *,
    warehouse_id: UUID,
    product_id: UUID,
    qty_needed: Decimal,
    currency: str,
) -> Decimal:
    """Consume oldest open FIFO layers and return total cost (quantized to currency)."""
    layers = list(
        (
            await session.scalars(
                select(FifoLayer)
                .where(
                    FifoLayer.warehouse_id == warehouse_id,
                    FifoLayer.product_id == product_id,
                    FifoLayer.remaining_quantity > 0,
                )
                .order_by(FifoLayer.received_at.asc(), FifoLayer.id.asc())
                .with_for_update()
            )
        ).all()
    )
    rem = qty_needed
    total_cost = Decimal("0")
    for layer in layers:
        if rem <= Decimal("0"):
            break
        take = min(rem, layer.remaining_quantity)
        layer.remaining_quantity = (layer.remaining_quantity - take).quantize(MONEY_SCALE)
        total_cost += take * layer.unit_cost
        rem = (rem - take).quantize(MONEY_SCALE)
    return quantize_currency(total_cost, currency)


def _apply_receipt_costing(
    *,
    session: AsyncSession,
    tenant_id: UUID,
    warehouse_id: UUID,
    product: Product,
    doc_id: UUID,
    bal: StockBalance,
    qty: Decimal,
    unit_cost: Decimal,
    currency: str,
    now: datetime,
) -> tuple[Decimal, Decimal, Decimal]:
    """Update balance value/avg_unit_cost for inbound stock and create FIFO layer if FIFO."""
    cost_in = quantize_currency(qty * unit_cost, currency)
    new_qty = (bal.quantity_on_hand + qty).quantize(MONEY_SCALE)
    new_val = quantize_currency(bal.total_value + cost_in, currency)
    bal.quantity_on_hand = new_qty
    bal.total_value = new_val
    bal.avg_unit_cost = (
        (new_val / new_qty).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP) if new_qty > 0 else ZERO
    )
    bal.movement_count += 1
    bal.updated_at = now
    if product.valuation_method == "fifo":
        session.add(
            FifoLayer(
                tenant_id=tenant_id,
                warehouse_id=warehouse_id,
                product_id=product.id,
                source_document_id=doc_id,
                received_at=now,
                unit_cost=unit_cost,
                original_quantity=qty,
                remaining_quantity=qty,
            )
        )
    return unit_cost, cost_in, new_val


async def _apply_outbound_costing(
    *,
    session: AsyncSession,
    warehouse_id: UUID,
    product: Product,
    bal: StockBalance,
    qty: Decimal,
    currency: str,
    now: datetime,
) -> tuple[Decimal, Decimal, Decimal]:
    """Compute COGS / outbound value using FIFO or AVCO and update StockBalance."""
    new_qty = (bal.quantity_on_hand - qty).quantize(MONEY_SCALE)
    if new_qty < bal.reserved_quantity:
        available = (bal.quantity_on_hand - bal.reserved_quantity).quantize(MONEY_SCALE)
        raise ConflictError(
            f"Insufficient available stock for product {product.id}: available "
            f"{format(available, 'f')}, requested {format(qty, 'f')}."
        )

    if new_qty == ZERO:
        # Flush exact remaining balance value so no rounding dust remains at 0 qty
        if product.valuation_method == "fifo":
            await _consume_fifo_layers(
                session,
                warehouse_id=warehouse_id,
                product_id=product.id,
                qty_needed=qty,
                currency=currency,
            )
        cost_out = quantize_currency(bal.total_value, currency)
        unit_cost_out = (
            (cost_out / qty).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP) if qty > 0 else ZERO
        )
        new_val = ZERO
    elif product.valuation_method == "fifo":
        cost_out = await _consume_fifo_layers(
            session,
            warehouse_id=warehouse_id,
            product_id=product.id,
            qty_needed=qty,
            currency=currency,
        )
        cost_out = min(cost_out, quantize_currency(bal.total_value, currency))
        unit_cost_out = (
            (cost_out / qty).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP) if qty > 0 else ZERO
        )
        new_val = max(ZERO, quantize_currency(bal.total_value - cost_out, currency))
    else:
        unit_cost_out = bal.avg_unit_cost
        cost_out = min(
            quantize_currency(qty * unit_cost_out, currency),
            quantize_currency(bal.total_value, currency),
        )
        new_val = max(ZERO, quantize_currency(bal.total_value - cost_out, currency))

    bal.quantity_on_hand = new_qty
    bal.total_value = new_val
    bal.avg_unit_cost = (
        (new_val / new_qty).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP) if new_qty > 0 else ZERO
    )
    bal.movement_count += 1
    bal.updated_at = now
    return unit_cost_out, (-cost_out).quantize(MONEY_SCALE), new_val


async def _apply_single_wh_move(
    session: AsyncSession,
    actor: Actor,
    *,
    doc_type: str,
    prefix: str,
    sign: int,
    data: StockMoveRequest,
) -> tuple[StockDocument, list[StockLedgerEntry]]:
    wh = await session.get(Warehouse, data.warehouse_id)
    if wh is None or not wh.is_active:
        raise NotFoundError("Active warehouse not found.")
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=wh.company_id)

    if data.idempotency_key:
        existing = await session.scalar(
            select(StockDocument).where(StockDocument.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            if existing.company_id != wh.company_id or existing.doc_type != doc_type:
                raise ConflictError("Idempotency key was already used for a different stock move.")
            return existing, await _load_doc_entries(session, existing.id)

    company = await session.get(Company, wh.company_id)
    currency = company.currency if company is not None else "AZN"

    # Collect per-line (product_id, qty, unit_cost) and lock balances in sorted product_id order
    line_items: list[tuple[UUID, Decimal, Decimal]] = []
    for ln in data.lines:
        qty = parse_exact_decimal(ln.quantity).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
        ucost = (
            parse_exact_decimal(ln.unit_cost).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
            if ln.unit_cost is not None
            else ZERO
        )
        line_items.append((ln.product_id, qty, ucost))

    # Deterministic product lock ordering prevents deadlocks under concurrent moves
    unique_pids = sorted({pid for pid, _, _ in line_items}, key=str)
    products: dict[UUID, Product] = {}
    for pid in unique_pids:
        prod = await session.get(Product, pid)
        if prod is None or not prod.is_active:
            raise NotFoundError(f"Active product {pid} not found.")
        products[pid] = prod

    doc_num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=wh.company_id, doc_type=prefix
    )
    doc = StockDocument(
        tenant_id=actor.tenant_id,
        company_id=wh.company_id,
        doc_type=doc_type,
        doc_number=doc_num,
        source_ref=data.source_ref,
        notes=data.notes,
        idempotency_key=data.idempotency_key,
    )
    session.add(doc)
    await session.flush()

    now = datetime.now(UTC)
    locked_balances: dict[UUID, StockBalance] = {}
    for pid in unique_pids:
        locked_balances[pid] = await _lock_balance(
            session, tenant_id=actor.tenant_id, warehouse_id=wh.id, product_id=pid
        )

    entries: list[StockLedgerEntry] = []
    total_abs_cost = Decimal("0")
    for pid, qty, input_cost in line_items:
        bal = locked_balances[pid]
        prod = products[pid]
        if sign > 0:
            eff_cost = input_cost if input_cost > ZERO else bal.avg_unit_cost
            u_cost, t_cost, val_after = _apply_receipt_costing(
                session=session,
                tenant_id=actor.tenant_id,
                warehouse_id=wh.id,
                product=prod,
                doc_id=doc.id,
                bal=bal,
                qty=qty,
                unit_cost=eff_cost,
                currency=currency,
                now=now,
            )
            delta = qty
        else:
            u_cost, t_cost, val_after = await _apply_outbound_costing(
                session=session,
                warehouse_id=wh.id,
                product=prod,
                bal=bal,
                qty=qty,
                currency=currency,
                now=now,
            )
            delta = (-qty).quantize(MONEY_SCALE)

        total_abs_cost += abs(t_cost)
        entry = StockLedgerEntry(
            tenant_id=actor.tenant_id,
            document_id=doc.id,
            warehouse_id=wh.id,
            product_id=pid,
            movement_type=doc_type,
            quantity_delta=delta,
            balance_after=bal.quantity_on_hand,
            unit_cost=u_cost,
            total_cost=t_cost,
            balance_value_after=val_after,
        )
        session.add(entry)
        entries.append(entry)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action=f"inventory.{doc_type}.recorded",
        resource_type="stock_document",
        resource_id=doc.id,
        payload={
            "doc_number": doc.doc_number,
            "warehouse_id": str(wh.id),
            "lines": len(entries),
            "total_cost": format(quantize_currency(total_abs_cost, currency), "f"),
        },
    )
    await session.flush()
    await emit_hook(
        "inventory.stock.moved",
        session,
        actor,
        {
            "company_id": wh.company_id,
            "document_id": doc.id,
            "doc_type": doc.doc_type,
            "doc_number": doc.doc_number,
            "currency": currency,
            "total_cost": quantize_currency(total_abs_cost, currency),
            "move_date": now.date(),
        },
    )
    await session.commit()
    return doc, entries


async def receive_stock(
    session: AsyncSession, actor: Actor, data: StockMoveRequest
) -> tuple[StockDocument, list[StockLedgerEntry]]:
    return await _apply_single_wh_move(
        session, actor, doc_type="receipt", prefix="RCV", sign=1, data=data
    )


async def ship_stock(
    session: AsyncSession, actor: Actor, data: StockMoveRequest
) -> tuple[StockDocument, list[StockLedgerEntry]]:
    return await _apply_single_wh_move(
        session, actor, doc_type="shipment", prefix="SHP", sign=-1, data=data
    )


async def transfer_stock(
    session: AsyncSession, actor: Actor, data: StockTransferRequest
) -> tuple[StockDocument, list[StockLedgerEntry]]:
    if data.from_warehouse_id == data.to_warehouse_id:
        raise ValidationError("Source and destination warehouses must differ.")

    src = await session.get(Warehouse, data.from_warehouse_id)
    dst = await session.get(Warehouse, data.to_warehouse_id)
    if src is None or not src.is_active or dst is None or not dst.is_active:
        raise NotFoundError("Active source and destination warehouses are required.")
    if src.company_id != dst.company_id:
        raise ConflictError("Transfers are restricted to warehouses within the same company.")

    await PolicyService.require(session, actor, "inventory.stock.write", company_id=src.company_id)

    if data.idempotency_key:
        existing = await session.scalar(
            select(StockDocument).where(StockDocument.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            if existing.company_id != src.company_id or existing.doc_type != "transfer":
                raise ConflictError(
                    "Idempotency key was already used for a different stock document."
                )
            return existing, await _load_doc_entries(session, existing.id)

    company = await session.get(Company, src.company_id)
    currency = company.currency if company is not None else "AZN"

    agg: dict[UUID, Decimal] = {}
    for ln in data.lines:
        qty = parse_exact_decimal(ln.quantity).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
        agg[ln.product_id] = (agg.get(ln.product_id, ZERO) + qty).quantize(MONEY_SCALE)

    sorted_pids = sorted(agg.keys(), key=str)
    products: dict[UUID, Product] = {}
    for pid in sorted_pids:
        prod = await session.get(Product, pid)
        if prod is None or not prod.is_active:
            raise NotFoundError(f"Active product {pid} not found.")
        products[pid] = prod

    doc_num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=src.company_id, doc_type="TRF"
    )
    doc = StockDocument(
        tenant_id=actor.tenant_id,
        company_id=src.company_id,
        doc_type="transfer",
        doc_number=doc_num,
        notes=data.notes,
        idempotency_key=data.idempotency_key,
    )
    session.add(doc)
    await session.flush()

    now = datetime.now(UTC)
    entries: list[StockLedgerEntry] = []
    # Lock ALL balance rows in global (warehouse_id, product_id) order to match reverse_document
    wh_pair = sorted((src.id, dst.id), key=str)
    locked_map: dict[tuple[UUID, UUID], StockBalance] = {}
    for wh_id in wh_pair:
        for pid in sorted_pids:
            locked_map[(wh_id, pid)] = await _lock_balance(
                session, tenant_id=actor.tenant_id, warehouse_id=wh_id, product_id=pid
            )

    for pid in sorted_pids:
        qty = agg[pid]
        prod = products[pid]
        src_bal = locked_map[(src.id, pid)]
        dst_bal = locked_map[(dst.id, pid)]

        u_out, t_out, src_val_after = await _apply_outbound_costing(
            session=session,
            warehouse_id=src.id,
            product=prod,
            bal=src_bal,
            qty=qty,
            currency=currency,
            now=now,
        )
        u_in, t_in, dst_val_after = _apply_receipt_costing(
            session=session,
            tenant_id=actor.tenant_id,
            warehouse_id=dst.id,
            product=prod,
            doc_id=doc.id,
            bal=dst_bal,
            qty=qty,
            unit_cost=u_out,
            currency=currency,
            now=now,
        )

        out_entry = StockLedgerEntry(
            tenant_id=actor.tenant_id,
            document_id=doc.id,
            warehouse_id=src.id,
            product_id=pid,
            movement_type="transfer_out",
            quantity_delta=(-qty).quantize(MONEY_SCALE),
            balance_after=src_bal.quantity_on_hand,
            unit_cost=u_out,
            total_cost=t_out,
            balance_value_after=src_val_after,
        )
        in_entry = StockLedgerEntry(
            tenant_id=actor.tenant_id,
            document_id=doc.id,
            warehouse_id=dst.id,
            product_id=pid,
            movement_type="transfer_in",
            quantity_delta=qty,
            balance_after=dst_bal.quantity_on_hand,
            unit_cost=u_in,
            total_cost=t_in,
            balance_value_after=dst_val_after,
        )
        session.add(out_entry)
        session.add(in_entry)
        entries.extend((out_entry, in_entry))

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.transfer.recorded",
        resource_type="stock_document",
        resource_id=doc.id,
        payload={"doc_number": doc.doc_number, "from": str(src.id), "to": str(dst.id)},
    )
    await session.commit()
    return doc, entries


async def reverse_document(
    session: AsyncSession, actor: Actor, document_id: UUID
) -> tuple[StockDocument, list[StockLedgerEntry]]:
    orig = await session.scalar(
        select(StockDocument).where(StockDocument.id == document_id).with_for_update()
    )
    if orig is None:
        raise NotFoundError("Stock document not found.")
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=orig.company_id)

    existing_rev = await session.scalar(
        select(StockDocument).where(StockDocument.reversed_document_id == orig.id)
    )
    if existing_rev is not None:
        return existing_rev, await _load_doc_entries(session, existing_rev.id)

    if orig.doc_type == "reversal":
        raise ConflictError("A reversal document cannot be reversed.")

    company = await session.get(Company, orig.company_id)
    currency = company.currency if company is not None else "AZN"

    orig_entries = await _load_doc_entries(session, orig.id)
    rev_num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=orig.company_id, doc_type="REV"
    )
    rev_doc = StockDocument(
        tenant_id=actor.tenant_id,
        company_id=orig.company_id,
        doc_type="reversal",
        doc_number=rev_num,
        reversed_document_id=orig.id,
        source_ref=orig.doc_number,
        notes=f"Reversal of {orig.doc_number}",
    )
    session.add(rev_doc)
    await session.flush()

    now = datetime.now(UTC)
    rev_entries: list[StockLedgerEntry] = []
    for entry in sorted(orig_entries, key=lambda e: (str(e.warehouse_id), str(e.product_id))):
        bal = await _lock_balance(
            session,
            tenant_id=actor.tenant_id,
            warehouse_id=entry.warehouse_id,
            product_id=entry.product_id,
        )
        prod = await session.get(Product, entry.product_id)
        delta = (-entry.quantity_delta).quantize(MONEY_SCALE)
        new_qty = (bal.quantity_on_hand + delta).quantize(MONEY_SCALE)
        if new_qty < 0:
            raise ConflictError(
                "Reversal would drive stock negative; reverse outbound moves first."
            )
        cost_delta = (-entry.total_cost).quantize(MONEY_SCALE)
        new_val = (
            ZERO
            if new_qty == ZERO
            else max(ZERO, quantize_currency(bal.total_value + cost_delta, currency))
        )
        bal.quantity_on_hand = new_qty
        bal.total_value = new_val
        bal.avg_unit_cost = (
            (new_val / new_qty).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
            if new_qty > 0
            else ZERO
        )
        bal.movement_count += 1
        bal.updated_at = now

        if prod is not None and prod.valuation_method == "fifo":
            if delta > ZERO:
                # Reversing an outbound move -> restore FIFO layer at original unit_cost
                session.add(
                    FifoLayer(
                        tenant_id=actor.tenant_id,
                        warehouse_id=entry.warehouse_id,
                        product_id=entry.product_id,
                        source_document_id=rev_doc.id,
                        received_at=now,
                        unit_cost=entry.unit_cost,
                        original_quantity=delta,
                        remaining_quantity=delta,
                    )
                )
            else:
                await _consume_fifo_layers(
                    session,
                    warehouse_id=entry.warehouse_id,
                    product_id=entry.product_id,
                    qty_needed=abs(delta),
                    currency=currency,
                )

        re = StockLedgerEntry(
            tenant_id=actor.tenant_id,
            document_id=rev_doc.id,
            warehouse_id=entry.warehouse_id,
            product_id=entry.product_id,
            movement_type="reversal",
            quantity_delta=delta,
            balance_after=new_qty,
            unit_cost=entry.unit_cost,
            total_cost=cost_delta,
            balance_value_after=new_val,
        )
        session.add(re)
        rev_entries.append(re)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.document.reversed",
        resource_type="stock_document",
        resource_id=rev_doc.id,
        payload={"reversed_document_id": str(orig.id), "doc_number": rev_num},
    )
    await session.commit()
    return rev_doc, rev_entries


async def record_stock_count(
    session: AsyncSession, actor: Actor, data: StockCountRequest
) -> tuple[StockDocument, list[StockLedgerEntry]]:
    wh = await session.get(Warehouse, data.warehouse_id)
    if wh is None or not wh.is_active:
        raise NotFoundError("Active warehouse not found.")
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=wh.company_id)

    if data.idempotency_key:
        existing = await session.scalar(
            select(StockDocument).where(StockDocument.idempotency_key == data.idempotency_key)
        )
        if existing is not None:
            if existing.company_id != wh.company_id or existing.doc_type != "stock_count":
                raise ConflictError("Idempotency key was already used for a different stock count.")
            return existing, await _load_doc_entries(session, existing.id)

    prod = await session.get(Product, data.product_id)
    if prod is None:
        raise NotFoundError("Product not found.")

    company = await session.get(Company, wh.company_id)
    currency = company.currency if company is not None else "AZN"

    bal = await _lock_balance(
        session, tenant_id=actor.tenant_id, warehouse_id=wh.id, product_id=data.product_id
    )
    if bal.movement_count != data.expected_movement_count:
        raise ConflictError("Stock changed while counting; reload balance and recount.")

    observed = parse_exact_decimal(data.counted_quantity).quantize(
        MONEY_SCALE, rounding=ROUND_HALF_UP
    )
    delta = (observed - bal.quantity_on_hand).quantize(MONEY_SCALE)

    doc_num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=wh.company_id, doc_type="CNT"
    )
    doc = StockDocument(
        tenant_id=actor.tenant_id,
        company_id=wh.company_id,
        doc_type="stock_count",
        doc_number=doc_num,
        notes=data.reason,
        idempotency_key=data.idempotency_key,
    )
    session.add(doc)
    await session.flush()

    now = datetime.now(UTC)
    entries: list[StockLedgerEntry] = []
    if delta != ZERO:
        if delta > ZERO:
            ucost = (
                parse_exact_decimal(data.unit_cost).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
                if data.unit_cost is not None
                else bal.avg_unit_cost
            )
            u_cost, t_cost, val_after = _apply_receipt_costing(
                session=session,
                tenant_id=actor.tenant_id,
                warehouse_id=wh.id,
                product=prod,
                doc_id=doc.id,
                bal=bal,
                qty=delta,
                unit_cost=ucost,
                currency=currency,
                now=now,
            )
        else:
            u_cost, t_cost, val_after = await _apply_outbound_costing(
                session=session,
                warehouse_id=wh.id,
                product=prod,
                bal=bal,
                qty=abs(delta),
                currency=currency,
                now=now,
            )
        entry = StockLedgerEntry(
            tenant_id=actor.tenant_id,
            document_id=doc.id,
            warehouse_id=wh.id,
            product_id=data.product_id,
            movement_type="adjustment",
            quantity_delta=delta,
            balance_after=observed,
            unit_cost=u_cost,
            total_cost=t_cost,
            balance_value_after=val_after,
        )
        session.add(entry)
        entries.append(entry)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.stock_count.recorded",
        resource_type="stock_document",
        resource_id=doc.id,
        payload={"doc_number": doc_num, "delta": format(delta, "f")},
    )
    await session.commit()
    return doc, entries


async def adjust_stock_reservation(
    session: AsyncSession, actor: Actor, data: StockReservationRequest
) -> StockBalanceOut:
    """Reserve (positive delta) or release (negative delta) stock for Available-To-Promise."""
    wh = await session.get(Warehouse, data.warehouse_id)
    if wh is None or not wh.is_active:
        raise NotFoundError("Active warehouse not found.")
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=wh.company_id)
    prod = await session.get(Product, data.product_id)
    if prod is None or not prod.is_active:
        raise NotFoundError("Active product not found.")

    bal = await _lock_balance(
        session, tenant_id=actor.tenant_id, warehouse_id=wh.id, product_id=prod.id
    )
    delta = parse_exact_decimal(data.quantity_delta).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    new_reserved = (bal.reserved_quantity + delta).quantize(MONEY_SCALE)
    if new_reserved < ZERO:
        raise ConflictError("Cannot release more stock than currently reserved.")
    if new_reserved > bal.quantity_on_hand:
        raise ConflictError(
            f"Insufficient unreserved stock: on hand {format(bal.quantity_on_hand, 'f')}, "
            f"requested reservation total {format(new_reserved, 'f')}."
        )
    bal.reserved_quantity = new_reserved
    bal.updated_at = datetime.now(UTC)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.stock.reservation_adjusted",
        resource_type="stock_balance",
        resource_id=f"{wh.id}:{prod.id}",
        payload={
            "delta": format(delta, "f"),
            "reserved_quantity": format(new_reserved, "f"),
            "reason": data.reason,
        },
    )
    await session.commit()
    return StockBalanceOut(
        warehouse_id=bal.warehouse_id,
        product_id=bal.product_id,
        sku=prod.sku,
        product_name=prod.name,
        unit=prod.unit,
        valuation_method=prod.valuation_method,
        quantity_on_hand=bal.quantity_on_hand,
        reserved_quantity=bal.reserved_quantity,
        available_to_promise=(bal.quantity_on_hand - bal.reserved_quantity).quantize(MONEY_SCALE),
        avg_unit_cost=bal.avg_unit_cost,
        total_value=bal.total_value,
        movement_count=bal.movement_count,
    )


async def upsert_reorder_point(
    session: AsyncSession, actor: Actor, data: ReorderPointUpsert
) -> ReorderPoint:
    wh = await session.get(Warehouse, data.warehouse_id)
    if wh is None:
        raise NotFoundError("Warehouse not found.")
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=wh.company_id)
    if await session.get(Product, data.product_id) is None:
        raise NotFoundError("Product not found.")

    min_qty = parse_exact_decimal(data.min_quantity).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    rp = await session.get(ReorderPoint, (actor.tenant_id, wh.id, data.product_id))
    if rp is None:
        rp = ReorderPoint(
            tenant_id=actor.tenant_id,
            warehouse_id=wh.id,
            product_id=data.product_id,
            min_quantity=min_qty,
        )
        session.add(rp)
    else:
        rp.min_quantity = min_qty

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.reorder_point.saved",
        resource_type="reorder_point",
        resource_id=f"{wh.id}:{data.product_id}",
        payload={"min_quantity": format(min_qty, "f")},
    )
    await session.commit()
    return rp


async def list_balances(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    product_id: UUID | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[StockBalanceOut], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "inventory.stock.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        allowed_whs = select(Warehouse.id).where(Warehouse.company_id.in_(allowed_companies))
        filters.append(StockBalance.warehouse_id.in_(allowed_whs))
    if warehouse_id is not None:
        filters.append(StockBalance.warehouse_id == warehouse_id)
    if product_id is not None:
        filters.append(StockBalance.product_id == product_id)
    if search and search.strip():
        pat = f"%{_escape_like(search.strip())}%"
        filters.append(
            or_(Product.sku.ilike(pat, escape="\\"), Product.name.ilike(pat, escape="\\"))
        )

    count_q = (
        select(func.count())
        .select_from(StockBalance)
        .join(
            Product,
            (Product.tenant_id == StockBalance.tenant_id) & (Product.id == StockBalance.product_id),
        )
        .where(*filters)
    )
    total = int((await session.scalar(count_q)) or 0)

    q = (
        select(StockBalance, Product, ReorderPoint.min_quantity)
        .join(
            Product,
            (Product.tenant_id == StockBalance.tenant_id) & (Product.id == StockBalance.product_id),
        )
        .outerjoin(
            ReorderPoint,
            (ReorderPoint.tenant_id == StockBalance.tenant_id)
            & (ReorderPoint.warehouse_id == StockBalance.warehouse_id)
            & (ReorderPoint.product_id == StockBalance.product_id),
        )
        .where(*filters)
        .order_by(Product.sku.asc(), StockBalance.warehouse_id.asc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(q)).all()
    items = [
        StockBalanceOut(
            warehouse_id=bal.warehouse_id,
            product_id=bal.product_id,
            sku=prod.sku,
            product_name=prod.name,
            unit=prod.unit,
            valuation_method=prod.valuation_method,
            quantity_on_hand=bal.quantity_on_hand,
            reserved_quantity=bal.reserved_quantity,
            available_to_promise=(bal.quantity_on_hand - bal.reserved_quantity).quantize(
                MONEY_SCALE
            ),
            avg_unit_cost=bal.avg_unit_cost,
            total_value=bal.total_value,
            movement_count=bal.movement_count,
            min_quantity=min_qty,
            below_reorder=min_qty is not None and bal.quantity_on_hand < min_qty,
        )
        for bal, prod, min_qty in rows
    ]
    return items, total


async def inventory_valuation(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    warehouse_id: UUID | None = None,
) -> InventoryValuationOut:
    """Return company-scoped Inventory Valuation Report (AVCO & FIFO)."""
    await PolicyService.require(session, actor, "inventory.stock.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    filters: list[ColumnElement[bool]] = [
        Warehouse.company_id == company_id,
        StockBalance.quantity_on_hand > ZERO,
    ]
    if warehouse_id is not None:
        filters.append(StockBalance.warehouse_id == warehouse_id)

    q = (
        select(StockBalance, Warehouse, Product)
        .join(
            Warehouse,
            (Warehouse.tenant_id == StockBalance.tenant_id)
            & (Warehouse.id == StockBalance.warehouse_id),
        )
        .join(
            Product,
            (Product.tenant_id == StockBalance.tenant_id) & (Product.id == StockBalance.product_id),
        )
        .where(*filters)
        .order_by(Warehouse.code.asc(), Product.sku.asc())
    )
    rows_raw = (await session.execute(q)).all()
    rows: list[InventoryValuationRow] = []
    tot_qty = ZERO
    tot_val = ZERO
    for bal, wh, prod in rows_raw:
        tot_qty = (tot_qty + bal.quantity_on_hand).quantize(MONEY_SCALE)
        tot_val = quantize_currency(tot_val + bal.total_value, company.currency)
        rows.append(
            InventoryValuationRow(
                warehouse_id=wh.id,
                warehouse_code=wh.code,
                warehouse_name=wh.name,
                product_id=prod.id,
                sku=prod.sku,
                product_name=prod.name,
                unit=prod.unit,
                valuation_method=prod.valuation_method,
                quantity_on_hand=bal.quantity_on_hand,
                avg_unit_cost=bal.avg_unit_cost,
                total_value=bal.total_value,
            )
        )
    return InventoryValuationOut(
        company_id=company_id,
        currency=company.currency,
        total_quantity=tot_qty,
        total_value=tot_val,
        rows=rows,
    )


async def list_ledger(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    product_id: UUID | None = None,
    movement_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[StockLedgerEntry], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "inventory.stock.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        allowed_whs = select(Warehouse.id).where(Warehouse.company_id.in_(allowed_companies))
        filters.append(StockLedgerEntry.warehouse_id.in_(allowed_whs))
    if warehouse_id is not None:
        filters.append(StockLedgerEntry.warehouse_id == warehouse_id)
    if product_id is not None:
        filters.append(StockLedgerEntry.product_id == product_id)
    if movement_type:
        filters.append(StockLedgerEntry.movement_type == movement_type)

    total = int(
        (await session.scalar(select(func.count(StockLedgerEntry.id)).where(*filters))) or 0
    )
    rows = list(
        (
            await session.scalars(
                select(StockLedgerEntry)
                .where(*filters)
                .order_by(StockLedgerEntry.created_at.desc(), StockLedgerEntry.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total
