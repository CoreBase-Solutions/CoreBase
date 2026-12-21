"""Sales FastAPI routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.sales import service
from corebase.modules.sales.models import (
    SalesOrder,
    SalesOrderLine,
    SalesQuotation,
    SalesQuotationLine,
)
from corebase.modules.sales.schemas import (
    OrderCreate,
    OrderOut,
    OrderUpdate,
    PriceCreate,
    PriceOut,
    QuotationCreate,
    QuotationOut,
    QuotationUpdate,
    SalesLineOut,
)

sales_router = APIRouter(prefix="/api/v1/sales", tags=["sales"])


def _quote_out(q: SalesQuotation, lines: list[SalesQuotationLine]) -> QuotationOut:
    out = QuotationOut.model_validate(q)
    out.lines = [SalesLineOut.model_validate(ln) for ln in lines]
    return out


def _order_out(o: SalesOrder, lines: list[SalesOrderLine]) -> OrderOut:
    out = OrderOut.model_validate(o)
    out.lines = [SalesLineOut.model_validate(ln) for ln in lines]
    return out


@sales_router.get("/prices/lookup", response_model=PriceOut | None)
async def prices_lookup(
    party_id: UUID,
    item_code: str = Query(min_length=1, max_length=64),
    currency: str = Query(default="AZN", min_length=3, max_length=3),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PriceOut | None:
    row = await service.lookup_price(
        session, actor, party_id=party_id, item_code=item_code, currency=currency
    )
    return PriceOut.model_validate(row) if row is not None else None


@sales_router.get("/prices", response_model=PaginatedResponse[PriceOut])
async def prices_list(
    party_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[PriceOut]:
    rows, total = await service.list_prices(
        session, actor, party_id=party_id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[PriceOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@sales_router.post("/prices", response_model=PriceOut, status_code=status.HTTP_201_CREATED)
async def prices_create(
    body: PriceCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PriceOut:
    return PriceOut.model_validate(await service.create_price(session, actor, body))


@sales_router.post("/prices/{price_id}/archive", response_model=PriceOut)
async def prices_archive(
    price_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PriceOut:
    return PriceOut.model_validate(await service.archive_price(session, actor, price_id))


@sales_router.get("/quotations", response_model=PaginatedResponse[QuotationOut])
async def quotations_list(
    company_id: UUID | None = None,
    quote_status: str | None = Query(default=None, alias="status"),
    party_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[QuotationOut]:
    rows, total = await service.list_quotations(
        session,
        actor,
        company_id=company_id,
        status=quote_status,
        party_id=party_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[_quote_out(q, lines) for q, lines in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@sales_router.post("/quotations", response_model=QuotationOut, status_code=status.HTTP_201_CREATED)
async def quotations_create(
    body: QuotationCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> QuotationOut:
    q, lines = await service.create_quotation(session, actor, body)
    return _quote_out(q, lines)


@sales_router.get("/quotations/{quotation_id}", response_model=QuotationOut)
async def quotations_get(
    quotation_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> QuotationOut:
    q, lines = await service.get_quotation(session, actor, quotation_id)
    return _quote_out(q, lines)


@sales_router.patch("/quotations/{quotation_id}", response_model=QuotationOut)
async def quotations_update(
    quotation_id: UUID,
    body: QuotationUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> QuotationOut:
    q, lines = await service.update_quotation(session, actor, quotation_id, body)
    return _quote_out(q, lines)


@sales_router.post(
    "/quotations/{quotation_id}/convert",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
)
async def quotations_convert(
    quotation_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    o, lines = await service.convert_quotation_to_order(session, actor, quotation_id)
    return _order_out(o, lines)


@sales_router.get("/orders", response_model=PaginatedResponse[OrderOut])
async def orders_list(
    company_id: UUID | None = None,
    order_status: str | None = Query(default=None, alias="status"),
    party_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[OrderOut]:
    rows, total = await service.list_orders(
        session,
        actor,
        company_id=company_id,
        status=order_status,
        party_id=party_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[_order_out(o, lines) for o, lines in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@sales_router.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def orders_create(
    body: OrderCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    o, lines = await service.create_order(session, actor, body)
    return _order_out(o, lines)


@sales_router.get("/orders/{order_id}", response_model=OrderOut)
async def orders_get(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    o, lines = await service.get_order(session, actor, order_id)
    return _order_out(o, lines)


@sales_router.patch("/orders/{order_id}", response_model=OrderOut)
async def orders_update(
    order_id: UUID,
    body: OrderUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    o, lines = await service.update_order(session, actor, order_id, body)
    return _order_out(o, lines)


@sales_router.post("/orders/{order_id}/confirm", response_model=OrderOut)
async def orders_confirm(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    o, lines = await service.confirm_order(session, actor, order_id)
    return _order_out(o, lines)


@sales_router.post("/orders/{order_id}/deliver", response_model=OrderOut)
async def orders_deliver(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    o, lines = await service.deliver_order(session, actor, order_id)
    return _order_out(o, lines)


@sales_router.post("/orders/{order_id}/cancel", response_model=OrderOut)
async def orders_cancel(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    o, lines = await service.cancel_order(session, actor, order_id)
    return _order_out(o, lines)
