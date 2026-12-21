"""Light MRP -> Inventory Production Completion connector (consume raw materials, receive FG)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.db import get_db, set_tenant_context
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.money import MONEY_SCALE, quantize_currency
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.modules.inventory import service as inv_service
from corebase.modules.inventory.schemas import StockMoveLineInput, StockMoveRequest
from corebase.modules.mrp.models import MrpBom, MrpBomLine, MrpWorkOrder
from corebase.modules.mrp.schemas import WorkOrderOut

mrp_inventory_router = APIRouter(prefix="/api/v1/mrp", tags=["mrp"])


@mrp_inventory_router.post("/work-orders/{wo_id}/complete", response_model=WorkOrderOut)
async def complete_work_order(
    wo_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> WorkOrderOut:
    """Complete a Work Order: consume BOM components via Inventory & receive finished goods."""
    wo = await session.scalar(
        select(MrpWorkOrder).where(MrpWorkOrder.id == wo_id).with_for_update()
    )
    if wo is None:
        raise NotFoundError("Work order not found.")
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=wo.company_id)
    if wo.status == "completed":
        return WorkOrderOut.model_validate(wo)
    if wo.status not in ("draft", "in_progress"):
        raise ConflictError(f"Cannot complete work order in status '{wo.status}'.")

    bom = await session.get(MrpBom, wo.bom_id)
    if bom is None:
        raise NotFoundError("BOM not found.")
    bom_lines = list(
        (await session.scalars(select(MrpBomLine).where(MrpBomLine.bom_id == bom.id))).all()
    )
    if not bom_lines:
        raise ConflictError("BOM has no component lines.")

    factor = wo.planned_quantity / bom.output_quantity
    ship_lines: list[StockMoveLineInput] = []
    est_cost = Decimal("0")
    for ln in bom_lines:
        req_qty = (ln.quantity * factor).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
        ship_lines.append(
            StockMoveLineInput(product_id=ln.component_product_id, quantity=format(req_qty, "f"))
        )
        est_cost += req_qty * ln.unit_cost_estimate

    # 1. Consume raw materials from warehouse (captures exact AVCO/FIFO cost from ledger entries)
    _ship_doc, ship_entries = await inv_service.ship_stock(
        session,
        actor,
        StockMoveRequest(
            warehouse_id=wo.warehouse_id,
            source_ref=wo.order_number,
            notes=f"MRP raw material consumption for {wo.order_number}",
            idempotency_key=f"mrp-consume:{wo.id}",
            lines=ship_lines,
        ),
    )
    actual_material_cost = sum((abs(e.total_cost) for e in ship_entries), Decimal("0"))
    total_cost = actual_material_cost if actual_material_cost > 0 else est_cost
    total_cost = quantize_currency(total_cost, "AZN").quantize(MONEY_SCALE)
    unit_cost = (total_cost / wo.planned_quantity).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)

    # Restore transaction-local tenant context after sub-service commit
    await set_tenant_context(session, actor.tenant_id)

    # 2. Receive finished goods at computed unit production cost
    await inv_service.receive_stock(
        session,
        actor,
        StockMoveRequest(
            warehouse_id=wo.warehouse_id,
            source_ref=wo.order_number,
            notes=f"MRP finished goods receipt for {wo.order_number}",
            idempotency_key=f"mrp-produce:{wo.id}",
            lines=[
                StockMoveLineInput(
                    product_id=bom.finished_product_id,
                    quantity=format(wo.planned_quantity, "f"),
                    unit_cost=format(unit_cost, "f"),
                )
            ],
        ),
    )

    await set_tenant_context(session, actor.tenant_id)
    wo = await session.scalar(
        select(MrpWorkOrder).where(MrpWorkOrder.id == wo_id).with_for_update()
    )
    assert wo is not None
    wo.produced_quantity = wo.planned_quantity
    wo.total_material_cost = total_cost
    wo.unit_production_cost = unit_cost
    wo.status = "completed"
    wo.completed_at = datetime.now(UTC)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="mrp.work_order.completed",
        resource_type="mrp_work_order",
        resource_id=wo.id,
        payload={
            "order_number": wo.order_number,
            "total_material_cost": format(total_cost, "f"),
            "unit_production_cost": format(unit_cost, "f"),
        },
    )
    await session.commit()
    return WorkOrderOut.model_validate(wo)
