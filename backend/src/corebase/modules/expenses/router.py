"""Expense Advances & Business Trips FastAPI routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.expenses import service
from corebase.modules.expenses.models import ExpenseAdvance, ExpenseItem
from corebase.modules.expenses.schemas import (
    ExpenseAdvanceCreate,
    ExpenseAdvanceOut,
    ExpenseItemCreate,
    ExpenseItemOut,
)

expenses_router = APIRouter(prefix="/api/v1/expenses", tags=["expenses"])


def _serialize(adv: ExpenseAdvance, items: list[ExpenseItem]) -> ExpenseAdvanceOut:
    out = ExpenseAdvanceOut.model_validate(adv)
    out.items = [ExpenseItemOut.model_validate(it) for it in items]
    return out


@expenses_router.get("/advances", response_model=PaginatedResponse[ExpenseAdvanceOut])
async def advances_list(
    company_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ExpenseAdvanceOut]:
    rows, total = await service.list_advances(
        session, actor, company_id=company_id, status=status_filter, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[_serialize(a, items) for a, items in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@expenses_router.post(
    "/advances", response_model=ExpenseAdvanceOut, status_code=status.HTTP_201_CREATED
)
async def advances_create(
    body: ExpenseAdvanceCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ExpenseAdvanceOut:
    adv, items = await service.create_advance(session, actor, body)
    return _serialize(adv, items)


@expenses_router.post(
    "/advances/{advance_id}/items",
    response_model=ExpenseAdvanceOut,
    status_code=status.HTTP_201_CREATED,
)
async def advance_add_item(
    advance_id: UUID,
    body: ExpenseItemCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ExpenseAdvanceOut:
    adv, items = await service.add_item(session, actor, advance_id, body)
    return _serialize(adv, items)


@expenses_router.post("/advances/{advance_id}/submit", response_model=ExpenseAdvanceOut)
async def advance_submit(
    advance_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ExpenseAdvanceOut:
    adv, items = await service.transition_advance(session, actor, advance_id, "submitted")
    return _serialize(adv, items)


@expenses_router.post("/advances/{advance_id}/approve", response_model=ExpenseAdvanceOut)
async def advance_approve(
    advance_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ExpenseAdvanceOut:
    adv, items = await service.transition_advance(session, actor, advance_id, "approved")
    return _serialize(adv, items)


@expenses_router.post("/advances/{advance_id}/settle", response_model=ExpenseAdvanceOut)
async def advance_settle(
    advance_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ExpenseAdvanceOut:
    adv, items = await service.transition_advance(session, actor, advance_id, "settled")
    return _serialize(adv, items)
