"""Light MRP services: BOM management and Work Order creation."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.mrp.models import MrpBom, MrpBomLine, MrpWorkOrder
from corebase.modules.mrp.schemas import BomCreate, WorkOrderCreate


async def list_boms(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[tuple[MrpBom, list[MrpBomLine]]]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "inventory.stock.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(MrpBom.company_id.in_(allowed))
    boms = list(
        (await session.scalars(select(MrpBom).where(*filters).order_by(MrpBom.code.asc()))).all()
    )
    if not boms:
        return []
    ids = [b.id for b in boms]
    all_lines = (await session.scalars(select(MrpBomLine).where(MrpBomLine.bom_id.in_(ids)))).all()
    by_bom: dict[UUID, list[MrpBomLine]] = {i: [] for i in ids}
    for ln in all_lines:
        by_bom[ln.bom_id].append(ln)
    return [(b, by_bom[b.id]) for b in boms]


async def create_bom(
    session: AsyncSession, actor: Actor, data: BomCreate
) -> tuple[MrpBom, list[MrpBomLine]]:
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=data.company_id)
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    bom = MrpBom(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        name=data.name,
        finished_product_id=data.finished_product_id,
        output_quantity=parse_exact_decimal(data.output_quantity).quantize(MONEY_SCALE),
    )
    session.add(bom)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"BOM code '{bom.code}' already exists.") from exc

    lines: list[MrpBomLine] = []
    for ln in data.lines:
        row = MrpBomLine(
            tenant_id=actor.tenant_id,
            bom_id=bom.id,
            component_product_id=ln.component_product_id,
            quantity=parse_exact_decimal(ln.quantity).quantize(MONEY_SCALE),
            unit_cost_estimate=parse_exact_decimal(ln.unit_cost_estimate).quantize(MONEY_SCALE),
        )
        session.add(row)
        lines.append(row)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="mrp.bom.created",
        resource_type="mrp_bom",
        resource_id=bom.id,
        payload={"code": bom.code, "lines": len(lines)},
    )
    await session.commit()
    return bom, lines


async def list_work_orders(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[MrpWorkOrder]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "inventory.stock.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(MrpWorkOrder.company_id.in_(allowed))
    return list(
        (
            await session.scalars(
                select(MrpWorkOrder).where(*filters).order_by(MrpWorkOrder.created_at.desc())
            )
        ).all()
    )


async def create_work_order(
    session: AsyncSession, actor: Actor, data: WorkOrderCreate
) -> MrpWorkOrder:
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=data.company_id)
    bom = await session.get(MrpBom, data.bom_id)
    if bom is None or bom.company_id != data.company_id:
        raise NotFoundError("BOM not found in company.")
    num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=data.company_id, doc_type="WO"
    )
    wo = MrpWorkOrder(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        order_number=num,
        bom_id=data.bom_id,
        warehouse_id=data.warehouse_id,
        cost_center_id=data.cost_center_id,
        planned_quantity=parse_exact_decimal(data.planned_quantity).quantize(MONEY_SCALE),
        status="draft",
        created_by=actor.user_id,
    )
    session.add(wo)
    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="mrp.work_order.created",
        resource_type="mrp_work_order",
        resource_id=wo.id,
        payload={"order_number": num},
    )
    await session.commit()
    return wo
