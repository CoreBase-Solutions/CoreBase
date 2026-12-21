"""Light MRP FastAPI routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.modules.mrp import service
from corebase.modules.mrp.schemas import (
    BomCreate,
    BomLineOut,
    BomOut,
    WorkOrderCreate,
    WorkOrderOut,
)

mrp_router = APIRouter(prefix="/api/v1/mrp", tags=["mrp"])


@mrp_router.get("/boms", response_model=list[BomOut])
async def boms_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[BomOut]:
    pairs = await service.list_boms(session, actor, company_id=company_id)
    out: list[BomOut] = []
    for b, lines in pairs:
        item = BomOut.model_validate(b)
        item.lines = [BomLineOut.model_validate(ln) for ln in lines]
        out.append(item)
    return out


@mrp_router.post("/boms", response_model=BomOut, status_code=status.HTTP_201_CREATED)
async def boms_create(
    body: BomCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> BomOut:
    b, lines = await service.create_bom(session, actor, body)
    item = BomOut.model_validate(b)
    item.lines = [BomLineOut.model_validate(ln) for ln in lines]
    return item


@mrp_router.get("/work-orders", response_model=list[WorkOrderOut])
async def work_orders_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[WorkOrderOut]:
    rows = await service.list_work_orders(session, actor, company_id=company_id)
    return [WorkOrderOut.model_validate(w) for w in rows]


@mrp_router.post("/work-orders", response_model=WorkOrderOut, status_code=status.HTTP_201_CREATED)
async def work_orders_create(
    body: WorkOrderCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> WorkOrderOut:
    return WorkOrderOut.model_validate(await service.create_work_order(session, actor, body))
