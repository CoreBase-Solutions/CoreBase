"""POS + Azerbaijan NKA E-Kassa Fiscalization connector."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.db import get_db
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.money import parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.localization.az.ekassa import FiscalReceiptRequest, get_ekassa_driver
from corebase.modules.pos.models import PosReceipt, PosShift
from corebase.modules.pos.schemas import PosReceiptCreateIn, PosReceiptOut

pos_ekassa_router = APIRouter(prefix="/api/v1/pos", tags=["pos"])
HUNDRED = Decimal("100")


@pos_ekassa_router.post(
    "/receipts", response_model=PosReceiptOut, status_code=status.HTTP_201_CREATED
)
async def create_fiscal_pos_receipt(
    body: PosReceiptCreateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PosReceiptOut:
    """Record a POS sale or refund receipt with split Cash+Card payment & NKA fiscalization."""
    shift = await session.scalar(
        select(PosShift).where(PosShift.id == body.shift_id).with_for_update()
    )
    if shift is None:
        raise NotFoundError("POS shift not found.")
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=shift.company_id
    )
    if shift.status != "open":
        raise ConflictError("Cannot issue receipt on a closed POS shift.")

    total = Decimal("0")
    vat_total = Decimal("0")
    items_payload: list[dict[str, Any]] = []
    for it in body.items:
        qty = parse_exact_decimal(it.quantity)
        price = parse_exact_decimal(it.unit_price)
        rate = parse_exact_decimal(it.vat_rate)
        line_gross = quantize_currency(qty * price, body.currency)
        # Tax-inclusive retail price breakdown: VAT = gross * rate / (100 + rate)
        line_vat = (
            quantize_currency(line_gross * rate / (HUNDRED + rate), body.currency)
            if rate > 0
            else Decimal("0")
        )
        total += line_gross
        vat_total += line_vat
        items_payload.append(
            {
                "name": it.name,
                "barcode": it.barcode,
                "quantity": format(qty, "f"),
                "unit_price": format(price, "f"),
                "vat_rate": format(rate, "f"),
                "line_total": format(line_gross, "f"),
            }
        )
    total = quantize_currency(total, body.currency)
    vat_total = quantize_currency(vat_total, body.currency)

    cash_amt = quantize_currency(parse_exact_decimal(body.cash_amount), body.currency)
    card_amt = quantize_currency(parse_exact_decimal(body.card_amount), body.currency)
    if cash_amt == 0 and card_amt == 0:
        cash_amt = total
    elif quantize_currency(cash_amt + card_amt, body.currency) != total:
        raise ConflictError(
            f"Split payment ({cash_amt} + {card_amt}) must equal receipt total ({total})."
        )

    rcpt_num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=shift.company_id, doc_type="POS-RC"
    )
    driver = get_ekassa_driver(shift.ekassa_driver)
    fiscal = driver.print_fiscal_receipt(
        FiscalReceiptRequest(
            receipt_number=rcpt_num,
            receipt_type=body.receipt_type,
            cash_amount=cash_amt,
            card_amount=card_amt,
            total_amount=total,
            vat_amount=vat_total,
            currency=body.currency,
        )
    )

    rcpt = PosReceipt(
        tenant_id=actor.tenant_id,
        company_id=shift.company_id,
        shift_id=shift.id,
        receipt_number=rcpt_num,
        receipt_type=body.receipt_type,
        cash_amount=cash_amt,
        card_amount=card_amt,
        total_amount=total,
        vat_amount=vat_total,
        currency=body.currency,
        fiscal_document_id=fiscal.fiscal_document_id,
        fiscal_qr_url=fiscal.fiscal_qr_url,
        items_json=items_payload,
        created_by=actor.user_id,
    )
    session.add(rcpt)

    if body.receipt_type == "sale":
        shift.total_cash_sales = quantize_currency(shift.total_cash_sales + cash_amt, body.currency)
        shift.total_card_sales = quantize_currency(shift.total_card_sales + card_amt, body.currency)
    else:
        shift.total_refunds = quantize_currency(shift.total_refunds + total, body.currency)

    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action=f"pos.receipt.{body.receipt_type}",
        resource_type="pos_receipt",
        resource_id=rcpt.id,
        payload={"receipt_number": rcpt_num, "fiscal_doc": fiscal.fiscal_document_id},
    )
    await session.commit()
    return PosReceiptOut.model_validate(rcpt)
