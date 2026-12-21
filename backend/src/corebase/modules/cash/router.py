"""Cashbook FastAPI routes (registers, KMO/KMI vouchers & printable PDF receipts)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.errors import NotFoundError
from corebase.core.pdf import render_document_pdf
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.cash import service
from corebase.modules.cash.models import CashVoucher
from corebase.modules.cash.schemas import (
    CashRegisterCreate,
    CashRegisterOut,
    CashVoucherCreate,
    CashVoucherOut,
)

cash_router = APIRouter(prefix="/api/v1/cash", tags=["cash"])


@cash_router.get("/registers", response_model=list[CashRegisterOut])
async def registers_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[CashRegisterOut]:
    rows = await service.list_registers(session, actor, company_id=company_id)
    return [CashRegisterOut.model_validate(r) for r in rows]


@cash_router.post("/registers", response_model=CashRegisterOut, status_code=status.HTTP_201_CREATED)
async def registers_create(
    body: CashRegisterCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CashRegisterOut:
    return CashRegisterOut.model_validate(await service.create_register(session, actor, body))


@cash_router.get("/vouchers", response_model=PaginatedResponse[CashVoucherOut])
async def vouchers_list(
    company_id: UUID | None = None,
    register_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[CashVoucherOut]:
    rows, total = await service.list_vouchers(
        session, actor, company_id=company_id, register_id=register_id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[CashVoucherOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@cash_router.post("/vouchers", response_model=CashVoucherOut, status_code=status.HTTP_201_CREATED)
async def vouchers_create(
    body: CashVoucherCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CashVoucherOut:
    voucher, monthly_out, warning = await service.create_voucher(session, actor, body)
    out = CashVoucherOut.model_validate(voucher)
    out.monthly_cash_out_total = monthly_out
    out.cash_limit_warning = warning
    return out


@cash_router.get("/vouchers/{voucher_id}/pdf")
async def voucher_pdf(
    voucher_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    v = await session.get(CashVoucher, voucher_id)
    if v is None:
        raise NotFoundError("Cash voucher not found.")
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=v.company_id)
    kind_title = (
        "CASH-IN ORDER (KASSA MEDAXIL ORDERI - KMO)"
        if v.voucher_type == "in"
        else "CASH-OUT ORDER (KASSA MEXARIC ORDERI - KMI)"
    )
    pdf_bytes = render_document_pdf(
        title=f"{kind_title}",
        subtitle=f"Voucher {v.voucher_number}",
        meta_pairs=[
            ("Voucher No.", v.voucher_number),
            ("Date", v.voucher_date.isoformat()),
            ("Counterparty / Person", v.counterparty_name),
            ("ID Document", v.person_id_doc or "-"),
            ("Basis / Purpose", v.basis),
            ("Amount", f"{v.amount:.2f} {v.currency}"),
            ("Register Balance After", f"{v.balance_after:.2f} {v.currency}"),
        ],
        footer="Cashier / Chief Accountant / Recipient Signatures — CoreBase ERP",
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{v.voucher_number}.pdf"'},
    )
