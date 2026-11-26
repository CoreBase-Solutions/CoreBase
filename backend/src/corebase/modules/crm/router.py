"""CRM FastAPI routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.crm import service
from corebase.modules.crm.schemas import (
    ActivityCreate,
    ActivityOut,
    DealCreate,
    DealOut,
    DealUpdate,
)

crm_router = APIRouter(prefix="/api/v1/crm", tags=["crm"])


@crm_router.get("/deals", response_model=PaginatedResponse[DealOut])
async def deals_list(
    stage: str | None = None,
    party_id: UUID | None = None,
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[DealOut]:
    rows, total = await service.list_deals(
        session,
        actor,
        stage=stage,
        party_id=party_id,
        search=search,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[DealOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@crm_router.post("/deals", response_model=DealOut, status_code=status.HTTP_201_CREATED)
async def deals_create(
    body: DealCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> DealOut:
    deal = await service.create_deal(session, actor, body)
    return DealOut.model_validate(deal)


@crm_router.patch("/deals/{deal_id}", response_model=DealOut)
async def deals_update(
    deal_id: UUID,
    body: DealUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> DealOut:
    deal = await service.update_deal(session, actor, deal_id, body)
    return DealOut.model_validate(deal)


@crm_router.get("/activities", response_model=PaginatedResponse[ActivityOut])
async def activities_list(
    party_id: UUID | None = None,
    deal_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ActivityOut]:
    rows, total = await service.list_activities(
        session, actor, party_id=party_id, deal_id=deal_id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[ActivityOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@crm_router.post("/activities", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
async def activities_create(
    body: ActivityCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ActivityOut:
    row = await service.create_activity(session, actor, body)
    return ActivityOut.model_validate(row)
