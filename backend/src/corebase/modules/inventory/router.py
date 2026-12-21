"""Inventory FastAPI routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.inventory import service
from corebase.modules.inventory.models import StockDocument, StockLedgerEntry
from corebase.modules.inventory.schemas import (
    InventoryValuationOut,
    LedgerEntryOut,
    ProductCategoryCreate,
    ProductCategoryOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    ReorderPointUpsert,
    StockBalanceOut,
    StockCountRequest,
    StockDocumentOut,
    StockMoveRequest,
    StockReservationRequest,
    StockTransferRequest,
    WarehouseCreate,
    WarehouseOut,
)

inventory_router = APIRouter(prefix="/api/v1/inventory", tags=["inventory"])


def _doc_out(doc: StockDocument, entries: list[StockLedgerEntry]) -> StockDocumentOut:
    out = StockDocumentOut.model_validate(doc)
    out.entries = [LedgerEntryOut.model_validate(e) for e in entries]
    return out


@inventory_router.get("/categories", response_model=list[ProductCategoryOut])
async def categories_list(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[ProductCategoryOut]:
    rows = await service.list_categories(session, actor)
    return [ProductCategoryOut.model_validate(r) for r in rows]


@inventory_router.post(
    "/categories", response_model=ProductCategoryOut, status_code=status.HTTP_201_CREATED
)
async def categories_create(
    body: ProductCategoryCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ProductCategoryOut:
    return ProductCategoryOut.model_validate(await service.create_category(session, actor, body))


@inventory_router.get("/products", response_model=PaginatedResponse[ProductOut])
async def products_list(
    search: str | None = Query(default=None, max_length=120),
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ProductOut]:
    rows, total = await service.list_products(
        session,
        actor,
        search=search,
        include_inactive=include_inactive,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[ProductOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@inventory_router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def products_create(
    body: ProductCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ProductOut:
    return ProductOut.model_validate(await service.create_product(session, actor, body))


@inventory_router.patch("/products/{product_id}", response_model=ProductOut)
async def products_update(
    product_id: UUID,
    body: ProductUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ProductOut:
    return ProductOut.model_validate(await service.update_product(session, actor, product_id, body))


@inventory_router.get("/warehouses", response_model=list[WarehouseOut])
async def warehouses_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[WarehouseOut]:
    rows = await service.list_warehouses(session, actor, company_id=company_id)
    return [WarehouseOut.model_validate(r) for r in rows]


@inventory_router.post(
    "/warehouses", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED
)
async def warehouses_create(
    body: WarehouseCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> WarehouseOut:
    return WarehouseOut.model_validate(await service.create_warehouse(session, actor, body))


@inventory_router.get("/balances", response_model=PaginatedResponse[StockBalanceOut])
async def balances_list(
    company_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    product_id: UUID | None = None,
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[StockBalanceOut]:
    rows, total = await service.list_balances(
        session,
        actor,
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        search=search,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(items=rows, total=total, limit=limit, offset=offset)


@inventory_router.get("/valuation", response_model=InventoryValuationOut)
async def get_inventory_valuation(
    company_id: UUID,
    warehouse_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InventoryValuationOut:
    return await service.inventory_valuation(
        session, actor, company_id=company_id, warehouse_id=warehouse_id
    )


@inventory_router.get("/ledger", response_model=PaginatedResponse[LedgerEntryOut])
async def ledger_list(
    company_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    product_id: UUID | None = None,
    movement_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[LedgerEntryOut]:
    rows, total = await service.list_ledger(
        session,
        actor,
        company_id=company_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        movement_type=movement_type,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[LedgerEntryOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@inventory_router.post(
    "/receipts", response_model=StockDocumentOut, status_code=status.HTTP_201_CREATED
)
async def stock_receive(
    body: StockMoveRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StockDocumentOut:
    doc, entries = await service.receive_stock(session, actor, body)
    return _doc_out(doc, entries)


@inventory_router.post(
    "/shipments", response_model=StockDocumentOut, status_code=status.HTTP_201_CREATED
)
async def stock_ship(
    body: StockMoveRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StockDocumentOut:
    doc, entries = await service.ship_stock(session, actor, body)
    return _doc_out(doc, entries)


@inventory_router.post(
    "/transfers", response_model=StockDocumentOut, status_code=status.HTTP_201_CREATED
)
async def stock_transfer(
    body: StockTransferRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StockDocumentOut:
    doc, entries = await service.transfer_stock(session, actor, body)
    return _doc_out(doc, entries)


@inventory_router.post(
    "/documents/{document_id}/reverse",
    response_model=StockDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def stock_reverse(
    document_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StockDocumentOut:
    doc, entries = await service.reverse_document(session, actor, document_id)
    return _doc_out(doc, entries)


@inventory_router.post(
    "/stock-counts", response_model=StockDocumentOut, status_code=status.HTTP_201_CREATED
)
async def stock_count(
    body: StockCountRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StockDocumentOut:
    doc, entries = await service.record_stock_count(session, actor, body)
    return _doc_out(doc, entries)


@inventory_router.post("/reservations", response_model=StockBalanceOut)
async def stock_reserve(
    body: StockReservationRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StockBalanceOut:
    return await service.adjust_stock_reservation(session, actor, body)


@inventory_router.put("/reorder-points", status_code=status.HTTP_204_NO_CONTENT)
async def reorder_point_save(
    body: ReorderPointUpsert,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await service.upsert_reorder_point(session, actor, body)
