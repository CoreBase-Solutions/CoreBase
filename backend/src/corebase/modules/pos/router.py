"""POS FastAPI routes (shifts X/Z-report & receipt list)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.modules.pos import service
from corebase.modules.pos.schemas import (
    PosReceiptOut,
    PosShiftCloseIn,
    PosShiftOpenIn,
    PosShiftOut,
)

pos_router = APIRouter(prefix="/api/v1/pos", tags=["pos"])


@pos_router.get("/shifts", response_model=list[PosShiftOut])
async def shifts_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[PosShiftOut]:
    return [
        PosShiftOut.model_validate(s)
        for s in await service.list_shifts(session, actor, company_id=company_id)
    ]


@pos_router.post("/shifts/open", response_model=PosShiftOut, status_code=status.HTTP_201_CREATED)
async def shifts_open(
    body: PosShiftOpenIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PosShiftOut:
    return PosShiftOut.model_validate(await service.open_shift(session, actor, body))


@pos_router.post("/shifts/{shift_id}/close", response_model=PosShiftOut)
async def shifts_close(
    shift_id: UUID,
    body: PosShiftCloseIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PosShiftOut:
    return PosShiftOut.model_validate(await service.close_shift(session, actor, shift_id, body))


@pos_router.get("/receipts", response_model=list[PosReceiptOut])
async def receipts_list(
    company_id: UUID | None = None,
    shift_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[PosReceiptOut]:
    rows = await service.list_receipts(session, actor, company_id=company_id, shift_id=shift_id)
    return [PosReceiptOut.model_validate(r) for r in rows]
