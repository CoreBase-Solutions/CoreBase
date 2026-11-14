"""CRM-owned aggregates over all tenant-visible records; no sibling dependencies."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from corebase_core import (
    PolicyService,
    SecurityContext,
    get_policy,
    get_security_context,
    get_settings,
    tenant_session,
)

router = APIRouter(tags=["crm"])


class CountGroup(BaseModel):
    label: str
    count: int


class PipelineAmount(BaseModel):
    currency: str
    amount: str


class Summary(BaseModel):
    contacts: int | None = None
    total_deals: int | None = None
    active_deals: int | None = None
    won_deals: int | None = None
    stages: list[CountGroup] = []
    pipeline: list[PipelineAmount] = []


@router.get("/summary", response_model=Summary)
async def summary(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> Summary:
    contacts = policy.check("corebase.crm.contact.read").allowed
    deals = policy.check("corebase.crm.deal.read").allowed
    if not contacts and not deals:
        policy.require("corebase.crm.contact.read")
    result = Summary()
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        if contacts:
            result.contacts = int(
                (
                    await session.execute(
                        text("SELECT count(*) FROM crm_contacts WHERE deactivated_at IS NULL")
                    )
                ).scalar_one()
            )
        if deals:
            row = (
                await session.execute(
                    text(
                        "SELECT count(*), count(*) FILTER (WHERE status = 'open'), count(*) "
                        "FILTER (WHERE status = 'won') FROM crm_deals"
                    )
                )
            ).one()
            result.total_deals, result.active_deals, result.won_deals = map(int, row)
            result.stages = [
                CountGroup(label=str(r[0]), count=int(r[1]))
                for r in (
                    await session.execute(
                        text(
                            "SELECT stage, count(*) FROM crm_deals WHERE status = 'open' GROUP "
                            "BY stage ORDER BY stage"
                        )
                    )
                ).all()
            ]
            result.pipeline = [
                PipelineAmount(currency=str(r[0]), amount=str(r[1]))
                for r in (
                    await session.execute(
                        text(
                            "SELECT currency, sum(expected_value) FROM crm_deals WHERE status = "
                            "'open' AND currency IS NOT NULL GROUP BY currency ORDER BY currency"
                        )
                    )
                ).all()
            ]
    return result
