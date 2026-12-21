"""Fixed Assets FastAPI routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.modules.assets import service
from corebase.modules.assets.schemas import (
    DepreciationEntryOut,
    DepreciationRunIn,
    DepreciationRunOut,
    FixedAssetCreate,
    FixedAssetOut,
)

assets_router = APIRouter(prefix="/api/v1/assets", tags=["assets"])


@assets_router.get("", response_model=list[FixedAssetOut])
async def assets_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[FixedAssetOut]:
    rows = await service.list_assets(session, actor, company_id=company_id)
    return [FixedAssetOut.model_validate(r) for r in rows]


@assets_router.post("", response_model=FixedAssetOut, status_code=status.HTTP_201_CREATED)
async def assets_create(
    body: FixedAssetCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> FixedAssetOut:
    return FixedAssetOut.model_validate(await service.create_asset(session, actor, body))


@assets_router.post(
    "/depreciation-run", response_model=DepreciationRunOut, status_code=status.HTTP_201_CREATED
)
async def depreciation_run(
    body: DepreciationRunIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> DepreciationRunOut:
    entries, tot_ifrs, tot_tax = await service.run_monthly_depreciation(session, actor, body)
    return DepreciationRunOut(
        year=body.year,
        month=body.month,
        assets_depreciated=len(entries),
        total_ifrs_depreciation=tot_ifrs,
        total_tax_depreciation=tot_tax,
        entries=[DepreciationEntryOut.model_validate(e) for e in entries],
    )


@assets_router.post("/{asset_id}/dispose", response_model=FixedAssetOut)
async def asset_dispose(
    asset_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> FixedAssetOut:
    return FixedAssetOut.model_validate(await service.dispose_asset(session, actor, asset_id))
