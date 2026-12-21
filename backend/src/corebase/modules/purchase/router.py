"""Purchase FastAPI routes."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.purchase import service
from corebase.modules.purchase.models import (
    PurchaseBill,
    PurchaseBillLine,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchasePayment,
)
from corebase.modules.purchase.schemas import (
    PurchaseLineOut,
    PurchaseOrderCreate,
    PurchaseOrderOut,
    PurchaseOrderReceive,
    PurchaseOrderUpdate,
    SupplierPaymentCreate,
    SupplierPaymentOut,
    VendorAgingRow,
    VendorBillCreate,
    VendorBillOut,
    VendorBillUpdate,
)

purchase_router = APIRouter(prefix="/api/v1/purchase", tags=["purchase"])


def _po_out(o: PurchaseOrder, lines: list[PurchaseOrderLine]) -> PurchaseOrderOut:
    out = PurchaseOrderOut.model_validate(o)
    out.lines = [PurchaseLineOut.model_validate(ln) for ln in lines]
    return out


def _bill_out(
    b: PurchaseBill, lines: list[PurchaseBillLine], payments: list[PurchasePayment]
) -> VendorBillOut:
    out = VendorBillOut.model_validate(b)
    out.lines = [PurchaseLineOut.model_validate(ln) for ln in lines]
    out.payments = [SupplierPaymentOut.model_validate(p) for p in payments]
    return out


@purchase_router.get("/orders", response_model=PaginatedResponse[PurchaseOrderOut])
async def po_list(
    company_id: UUID | None = None,
    po_status: str | None = Query(default=None, alias="status"),
    party_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[PurchaseOrderOut]:
    rows, total = await service.list_orders(
        session,
        actor,
        company_id=company_id,
        status=po_status,
        party_id=party_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[_po_out(o, lines) for o, lines in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@purchase_router.get("/orders/{order_id}", response_model=PurchaseOrderOut)
async def po_get(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PurchaseOrderOut:
    o, lines = await service.get_order(session, actor, order_id)
    return _po_out(o, lines)


@purchase_router.post(
    "/orders", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED
)
async def po_create(
    body: PurchaseOrderCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PurchaseOrderOut:
    o, lines = await service.create_order(session, actor, body)
    return _po_out(o, lines)


@purchase_router.patch("/orders/{order_id}", response_model=PurchaseOrderOut)
async def po_update(
    order_id: UUID,
    body: PurchaseOrderUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PurchaseOrderOut:
    o, lines = await service.update_order(session, actor, order_id, body)
    return _po_out(o, lines)


@purchase_router.post("/orders/{order_id}/confirm", response_model=PurchaseOrderOut)
async def po_confirm(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PurchaseOrderOut:
    o, lines = await service.confirm_order(session, actor, order_id)
    return _po_out(o, lines)


@purchase_router.post("/orders/{order_id}/receive", response_model=PurchaseOrderOut)
async def po_receive(
    order_id: UUID,
    body: PurchaseOrderReceive | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PurchaseOrderOut:
    o, lines = await service.receive_order(
        session, actor, order_id, delivery_note=body.delivery_note if body else None
    )
    return _po_out(o, lines)


@purchase_router.post("/orders/{order_id}/cancel", response_model=PurchaseOrderOut)
async def po_cancel(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PurchaseOrderOut:
    o, lines = await service.cancel_order(session, actor, order_id)
    return _po_out(o, lines)


@purchase_router.post(
    "/orders/{order_id}/create-bill",
    response_model=VendorBillOut,
    status_code=status.HTTP_201_CREATED,
)
async def po_create_bill(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VendorBillOut:
    b, lines, payments = await service.create_bill_from_order(session, actor, order_id)
    return _bill_out(b, lines, payments)


@purchase_router.get("/bills", response_model=PaginatedResponse[VendorBillOut])
async def bills_list(
    company_id: UUID | None = None,
    bill_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[VendorBillOut]:
    rows, total = await service.list_bills(
        session, actor, company_id=company_id, status=bill_status, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[_bill_out(b, lines, payments) for b, lines, payments in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@purchase_router.get("/bills/{bill_id}", response_model=VendorBillOut)
async def bills_get(
    bill_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VendorBillOut:
    b, lines, payments = await service.get_bill(session, actor, bill_id)
    return _bill_out(b, lines, payments)


@purchase_router.patch("/bills/{bill_id}", response_model=VendorBillOut)
async def bills_update(
    bill_id: UUID,
    body: VendorBillUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VendorBillOut:
    b, lines, payments = await service.update_bill(session, actor, bill_id, body)
    return _bill_out(b, lines, payments)


@purchase_router.post("/bills/{bill_id}/void", response_model=VendorBillOut)
async def bills_void(
    bill_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VendorBillOut:
    b, lines, payments = await service.void_bill(session, actor, bill_id)
    return _bill_out(b, lines, payments)


@purchase_router.post("/bills", response_model=VendorBillOut, status_code=status.HTTP_201_CREATED)
async def bills_create(
    body: VendorBillCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VendorBillOut:
    b, lines, payments = await service.create_bill(session, actor, body)
    return _bill_out(b, lines, payments)


@purchase_router.post("/bills/{bill_id}/post", response_model=VendorBillOut)
async def bills_post(
    bill_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> VendorBillOut:
    b, lines, payments = await service.post_bill(session, actor, bill_id)
    return _bill_out(b, lines, payments)


@purchase_router.post(
    "/bills/{bill_id}/payments",
    response_model=SupplierPaymentOut,
    status_code=status.HTTP_201_CREATED,
)
async def bills_record_payment(
    bill_id: UUID,
    body: SupplierPaymentCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> SupplierPaymentOut:
    _, payment = await service.record_supplier_payment(session, actor, bill_id, body)
    return SupplierPaymentOut.model_validate(payment)


@purchase_router.get("/aging", response_model=list[VendorAgingRow])
async def purchase_ap_aging(
    company_id: UUID | None = None,
    as_of: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[VendorAgingRow]:
    return await service.payables_aging(session, actor, company_id=company_id, as_of=as_of)
