"""Explicit v1 handoff from a recorded supplier delivery to Inventory."""

from typing import Annotated, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException, Response, status

from corebase_core import AuditService, PolicyService, get_settings, tenant_session
from corebase_core.api.module_access import require_module_enabled
from corebase_core.api.security import SecurityContext, get_security_context, require_permission
from corebase_inventory.catalog import CATALOG_READ, WAREHOUSE_READ
from corebase_inventory.errors import InventoryError
from corebase_inventory.quantities import QuantityError
from corebase_inventory.stock import RECEIPT_MANAGE, RECEIPT_READ, StockService
from corebase_purchase.orders import ORDER_READ, PurchaseOrderService

from .stock_handoff import StockHandoffBody, StockHandoffOut, lock_handoff, stock_lines

router_purchase_inventory = APIRouter(
    prefix="/purchase/orders/{order_id}/stock-receipt",
    tags=["purchase-inventory"],
    dependencies=[
        Depends(require_module_enabled("corebase.purchase")),
        Depends(require_module_enabled("corebase.inventory")),
        Depends(require_permission(ORDER_READ)),
        Depends(require_permission(RECEIPT_READ)),
    ],
)


def _receipt_id(tenant_id: UUID, order_id: UUID) -> UUID:
    # Persistent identity, shared by every operator and preserved after reversal.
    return uuid5(NAMESPACE_URL, f"corebase.purchase.stock-receipt.v1:{tenant_id}:{order_id}")


def _summary(row: dict[str, Any]) -> StockHandoffOut:
    return StockHandoffOut(id=UUID(row["id"]), number=row["receipt_number"], status=row["status"])


@router_purchase_inventory.get("", response_model=StockHandoffOut | None)
async def get_stock_receipt(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> StockHandoffOut | None:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        order = await PurchaseOrderService(session).get_order(order_id)
        if order is None:
            raise HTTPException(404, "Purchase order not found.")
        row = await StockService(session).get_receipt(_receipt_id(ctx.tenant_id, order_id))
    return _summary(row) if row is not None else None


@router_purchase_inventory.post(
    "",
    response_model=StockHandoffOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(require_permission(CATALOG_READ)),
        Depends(require_permission(WAREHOUSE_READ)),
    ],
)
async def post_stock_receipt(
    order_id: UUID,
    body: StockHandoffBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(RECEIPT_MANAGE))],
) -> StockHandoffOut:
    receipt_id = _receipt_id(ctx.tenant_id, order_id)
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        order = await PurchaseOrderService(session).get_order(order_id)
        if order is None:
            raise HTTPException(404, "Purchase order not found.")
        if order["status"] != "confirmed" or order["received_at"] is None:
            raise HTTPException(409, "Record the supplier delivery before adding it to stock.")

        await lock_handoff(session, receipt_id)
        stock = StockService(session)
        existing = await stock.get_receipt(receipt_id)
        if existing is not None:
            if existing["warehouse_id"] != str(body.warehouse_id):
                raise HTTPException(
                    409, "This delivery already has an Inventory receipt. Reload to see it."
                )
            response.status_code = status.HTTP_200_OK
            return _summary(existing)

        lines = await stock_lines(session, order["lines"])
        audit = AuditService(session)
        try:
            result = await stock.receive(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=audit,
                actor=ctx.actor,
                actor_id=str(ctx.user_id),
                warehouse_id=body.warehouse_id,
                company_id=UUID(order["company_id"]),
                lines=lines,
                receipt_id=receipt_id,
            )
        except (InventoryError, QuantityError) as exc:
            raise HTTPException(409, str(exc)) from exc
        await audit.record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.purchase.stock_receipt_posted",
            resource_type="purchase_order",
            resource_id=str(order_id),
            context={"receipt_id": str(receipt_id), "receipt_number": result["receipt_number"]},
        )
    return StockHandoffOut(id=receipt_id, number=result["receipt_number"], status="received")
