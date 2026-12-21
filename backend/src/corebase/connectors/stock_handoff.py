"""Optional stock handoff connectors: PO -> Inventory Receipt and SO -> Inventory Shipment.

Modules remain 100% independent; these routes mount only when both participating
modules are deployed and check permissions/consent for both sides via PolicyService.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.errors import ConflictError, ValidationError
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput
from corebase.modules.inventory import service as inv_service
from corebase.modules.inventory.models import Product, Warehouse
from corebase.modules.inventory.router import _doc_out
from corebase.modules.inventory.schemas import (
    StockDocumentOut,
    StockMoveLineInput,
    StockMoveRequest,
)
from corebase.modules.purchase import service as purchase_service
from corebase.modules.sales import service as sales_service


class _OrderLineLike(Protocol):
    product_id: UUID | None
    item_code: str | None
    unit: str
    quantity: Decimal
    unit_price: Decimal


class WarehouseHandoffRequest(StrictInput):
    warehouse_id: UUID


async def _match_lines_to_products(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    warehouse_id: UUID,
    lines: Sequence[_OrderLineLike],
    include_unit_cost: bool = False,
) -> list[StockMoveLineInput]:
    await PolicyService.require(session, actor, "inventory.product.read")
    wh = await session.get(Warehouse, warehouse_id)
    if wh is None or not wh.is_active or wh.company_id != company_id:
        raise ConflictError("Warehouse must belong to the order's legal company.")

    matched: list[StockMoveLineInput] = []
    for ln in lines:
        prod: Product | None = None
        if ln.product_id is not None:
            prod = await session.get(Product, ln.product_id)
            if prod is None or not prod.is_active:
                raise ConflictError(f"Active inventory product not found for id '{ln.product_id}'.")
        else:
            if not ln.item_code or not ln.item_code.strip():
                raise ValidationError(
                    "Every order line must carry a product_id or an item_code matching a SKU."
                )
            sku = ln.item_code.strip().upper()
            prod = await session.scalar(
                select(Product).where(Product.sku == sku, Product.is_active.is_(True))
            )
            if prod is None:
                raise ConflictError(f"Active inventory product not found for SKU '{sku}'.")
        if prod.unit.upper() != ln.unit.strip().upper():
            raise ConflictError(
                f"Unit mismatch for SKU '{prod.sku}': order uses '{ln.unit}', "
                f"inventory uses '{prod.unit}'."
            )
        matched.append(
            StockMoveLineInput(
                product_id=prod.id,
                quantity=format(ln.quantity, "f"),
                unit_cost=format(ln.unit_price, "f") if include_unit_cost else None,
            )
        )
    return matched


purchase_inventory_router = APIRouter(prefix="/api/v1/purchase", tags=["connectors"])
sales_inventory_router = APIRouter(prefix="/api/v1/sales", tags=["connectors"])


@purchase_inventory_router.post(
    "/orders/{order_id}/receive-to-inventory",
    response_model=StockDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def purchase_order_to_inventory_receipt(
    order_id: UUID,
    body: WarehouseHandoffRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StockDocumentOut:
    order, po_lines = await purchase_service.get_order(session, actor, order_id)
    if order.status not in ("confirmed", "received"):
        raise ConflictError("Only confirmed or received purchase orders can be added to stock.")

    move_lines = await _match_lines_to_products(
        session,
        actor,
        company_id=order.company_id,
        warehouse_id=body.warehouse_id,
        lines=po_lines,
        include_unit_cost=True,
    )
    req = StockMoveRequest(
        warehouse_id=body.warehouse_id,
        source_ref=order.order_number,
        notes=f"Receipt from PO {order.order_number}",
        idempotency_key=f"po-rcv:{order.id}",
        lines=move_lines,
    )
    doc, entries = await inv_service.receive_stock(session, actor, req)
    return _doc_out(doc, entries)


@sales_inventory_router.post(
    "/orders/{order_id}/ship-from-inventory",
    response_model=StockDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def sales_order_to_inventory_shipment(
    order_id: UUID,
    body: WarehouseHandoffRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StockDocumentOut:
    order, so_lines = await sales_service.get_order(session, actor, order_id)
    if order.status not in ("confirmed", "delivered"):
        raise ConflictError("Only confirmed or delivered sales orders can be shipped from stock.")

    move_lines = await _match_lines_to_products(
        session,
        actor,
        company_id=order.company_id,
        warehouse_id=body.warehouse_id,
        lines=so_lines,
    )
    req = StockMoveRequest(
        warehouse_id=body.warehouse_id,
        source_ref=order.order_number,
        notes=f"Shipment for SO {order.order_number}",
        idempotency_key=f"so-shp:{order.id}",
        lines=move_lines,
    )
    doc, entries = await inv_service.ship_stock(session, actor, req)
    return _doc_out(doc, entries)
