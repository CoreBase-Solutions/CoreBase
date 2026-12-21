"""Optional connector: create a draft Invoice from a confirmed Sales Order.

Keeps ``sales`` and ``invoicing`` 100% independent — this bridge is mounted
only when BOTH modules are selected in deployment, and checks both modules'
tenant activation, consent, and RBAC grants via PolicyService.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.errors import ConflictError
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.modules.invoicing import service as invoicing_service
from corebase.modules.invoicing.router import _invoice_out
from corebase.modules.invoicing.schemas import InvoiceCreate, InvoiceLineInput, InvoiceOut
from corebase.modules.sales import service as sales_service

sales_invoicing_router = APIRouter(prefix="/api/v1/sales", tags=["connectors"])


@sales_invoicing_router.post(
    "/orders/{order_id}/create-invoice",
    response_model=InvoiceOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_invoice_from_sales_order(
    order_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    order, order_lines = await sales_service.get_order(session, actor, order_id)
    if order.status not in ("confirmed", "delivered"):
        raise ConflictError("Only confirmed or delivered sales orders can be invoiced.")

    payload = InvoiceCreate(
        company_id=order.company_id,
        party_id=order.party_id,
        currency=order.currency,
        due_date=datetime.now(UTC).date() + timedelta(days=14),
        source_ref=order.order_number,
        notes=order.notes,
        idempotency_key=f"so:{order.id}",
        lines=[
            InvoiceLineInput(
                product_id=ln.product_id,
                item_code=ln.item_code,
                description=ln.description,
                unit=ln.unit,
                quantity=format(ln.quantity, "f"),
                unit_price=format(ln.unit_price, "f"),
                tax_rate=format(ln.tax_rate, "f"),
            )
            for ln in order_lines
        ],
    )
    inv, inv_lines, payments = await invoicing_service.create_invoice(session, actor, payload)
    return _invoice_out(inv, inv_lines, payments)
