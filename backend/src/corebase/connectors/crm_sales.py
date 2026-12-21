"""Optional connector: convert a CRM Deal into a Sales Quotation."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.errors import NotFoundError
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput
from corebase.modules.crm.models import CrmDeal
from corebase.modules.sales import service as sales_service
from corebase.modules.sales.router import _quote_out
from corebase.modules.sales.schemas import QuotationCreate, QuotationOut, SalesLineInput

crm_sales_router = APIRouter(prefix="/api/v1/crm", tags=["connectors"])


class DealToQuotationRequest(StrictInput):
    company_id: UUID
    tax_rate: str = "0"


@crm_sales_router.post(
    "/deals/{deal_id}/create-quotation",
    response_model=QuotationOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_quotation_from_deal(
    deal_id: UUID,
    body: DealToQuotationRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> QuotationOut:
    await PolicyService.require(session, actor, "crm.deal.read")
    deal = await session.get(CrmDeal, deal_id)
    if deal is None:
        raise NotFoundError("Deal not found.")
    q_in = QuotationCreate(
        company_id=body.company_id,
        party_id=deal.party_id,
        currency=deal.currency,
        notes=deal.notes or f"Converted from CRM Deal: {deal.title}",
        idempotency_key=f"deal-quote:{deal.id}",
        lines=[
            SalesLineInput(
                description=deal.title,
                unit="EA",
                quantity="1",
                unit_price=format(deal.amount, "f"),
                tax_rate=body.tax_rate,
            )
        ],
    )
    quote, lines = await sales_service.create_quotation(session, actor, q_in)
    return _quote_out(quote, lines)
