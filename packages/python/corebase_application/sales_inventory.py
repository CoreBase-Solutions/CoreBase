"""Explicit v1 handoff from a confirmed sales order to Inventory dispatch."""

from typing import Annotated, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException, Response, status

from corebase_core import AuditService, PolicyService, get_settings, tenant_session
from corebase_core.api.module_access import require_module_enabled
from corebase_core.api.security import SecurityContext, get_security_context, require_permission
from corebase_inventory.catalog import CATALOG_READ, WAREHOUSE_READ
from corebase_inventory.errors import InventoryError
from corebase_inventory.quantities import QuantityError
from corebase_inventory.stock import SHIPMENT_MANAGE, SHIPMENT_READ, StockService
from corebase_sales.orders import ORDER_READ, SalesOrderService

from .stock_handoff import StockHandoffBody, StockHandoffOut, lock_handoff, stock_lines

router_sales_inventory = APIRouter(
    prefix="/sales/orders/{order_id}/stock-shipment",
    tags=["sales-inventory"],
    dependencies=[
        Depends(require_module_enabled("corebase.sales")),
        Depends(require_module_enabled("corebase.inventory")),
        Depends(require_permission(ORDER_READ)),
        Depends(require_permission(SHIPMENT_READ)),
    ],
)


def _shipment_id(tenant_id: UUID, order_id: UUID) -> UUID:
    return uuid5(NAMESPACE_URL, f"corebase.sales.stock-shipment.v1:{tenant_id}:{order_id}")


def _summary(row: dict[str, Any]) -> StockHandoffOut:
    return StockHandoffOut(id=UUID(row["id"]), number=row["shipment_number"], status=row["status"])


@router_sales_inventory.get("", response_model=StockHandoffOut | None)
async def get_stock_shipment(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> StockHandoffOut | None:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        if await SalesOrderService(session).get_order(order_id) is None:
            raise HTTPException(404, "Sales order not found.")
        row = await StockService(session).get_shipment(_shipment_id(ctx.tenant_id, order_id))
    return _summary(row) if row is not None else None


@router_sales_inventory.post(
    "",
    response_model=StockHandoffOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(require_permission(CATALOG_READ)),
        Depends(require_permission(WAREHOUSE_READ)),
    ],
)
async def post_stock_shipment(
    order_id: UUID,
    body: StockHandoffBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(SHIPMENT_MANAGE))],
) -> StockHandoffOut:
    shipment_id = _shipment_id(ctx.tenant_id, order_id)
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        order = await SalesOrderService(session).get_order(order_id, for_share=True)
        if order is None:
            raise HTTPException(404, "Sales order not found.")

        await lock_handoff(session, shipment_id)
        stock = StockService(session)
        existing = await stock.get_shipment(shipment_id)
        if existing is not None:
            if existing["warehouse_id"] != str(body.warehouse_id):
                raise HTTPException(
                    409, "This order already has an Inventory shipment. Reload to see it."
                )
            response.status_code = status.HTTP_200_OK
            return _summary(existing)
        if order["status"] != "confirmed":
            raise HTTPException(
                409, "Only confirmed orders awaiting delivery can be shipped from stock."
            )

        lines = await stock_lines(session, order["lines"])
        audit = AuditService(session)
        try:
            result = await stock.ship(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=audit,
                actor=ctx.actor,
                actor_id=str(ctx.user_id),
                warehouse_id=body.warehouse_id,
                company_id=UUID(order["company_id"]),
                lines=lines,
                shipment_id=shipment_id,
            )
        except (InventoryError, QuantityError) as exc:
            message = str(exc)
            if message.startswith("insufficient stock"):
                message = "There is not enough stock in this warehouse for all order items."
            raise HTTPException(409, message) from exc
        await audit.record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.sales.stock_shipment_posted",
            resource_type="sales_order",
            resource_id=str(order_id),
            context={"shipment_id": str(shipment_id), "shipment_number": result["shipment_number"]},
        )
    return StockHandoffOut(id=shipment_id, number=result["shipment_number"], status="shipped")
