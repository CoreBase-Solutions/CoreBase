"""1-Click Bank Transaction Reconciliation connector (BankTransaction to Invoice/Bill)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.db import get_db, set_tenant_context
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput
from corebase.modules.banking.models import BankTransaction
from corebase.modules.banking.schemas import BankTransactionOut
from corebase.modules.invoicing import service as invoicing_service
from corebase.modules.invoicing.schemas import PaymentCreate
from corebase.modules.purchase import service as purchase_service
from corebase.modules.purchase.schemas import SupplierPaymentCreate

banking_tx_reconcile_router = APIRouter(prefix="/api/v1/banking", tags=["banking"])


class ReconcileTransactionIn(StrictInput):
    invoice_id: UUID | None = None
    bill_id: UUID | None = None
    vat_deposit_amount: str = "0"


@banking_tx_reconcile_router.post(
    "/transactions/{tx_id}/reconcile",
    response_model=BankTransactionOut,
)
async def reconcile_bank_transaction(
    tx_id: UUID,
    body: ReconcileTransactionIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> BankTransactionOut:
    """Reconcile a persisted bank transaction against a customer invoice or vendor bill."""
    if (body.invoice_id is None) == (body.bill_id is None):
        raise ValidationError("Provide exactly one of invoice_id or bill_id.")

    tx = await session.scalar(
        select(BankTransaction).where(BankTransaction.id == tx_id).with_for_update()
    )
    if tx is None:
        raise NotFoundError("Bank transaction not found.")
    await PolicyService.require(session, actor, "accounting.entry.draft", company_id=tx.company_id)
    if tx.status != "unmatched":
        raise ConflictError(f"Bank transaction is already '{tx.status}'.")

    if body.invoice_id is not None:
        if tx.direction != "credit":
            raise ConflictError(
                "Only incoming (credit) bank transactions can reconcile an invoice."
            )
        await invoicing_service.record_payment(
            session,
            actor,
            body.invoice_id,
            PaymentCreate(
                payment_date=tx.tx_date,
                amount=format(tx.amount, "f"),
                method="bank_transfer",
                reference=tx.reference[:120] if tx.reference else f"BANK-{str(tx.id)[:8]}",
                notes=f"Reconciled from bank transaction {tx.id}",
                idempotency_key=f"bank-tx:{tx.id}",
            ),
        )
        await set_tenant_context(session, actor.tenant_id)
        tx = await session.scalar(
            select(BankTransaction).where(BankTransaction.id == tx_id).with_for_update()
        )
        assert tx is not None
        tx.reconciled_invoice_id = body.invoice_id
    else:
        assert body.bill_id is not None
        if tx.direction != "debit":
            raise ConflictError(
                "Only outgoing (debit) bank transactions can reconcile a vendor bill."
            )
        await purchase_service.record_supplier_payment(
            session,
            actor,
            body.bill_id,
            SupplierPaymentCreate(
                payment_date=tx.tx_date,
                amount=format(tx.amount, "f"),
                vat_deposit_amount=body.vat_deposit_amount,
                method="bank_transfer",
                reference=tx.reference[:120] if tx.reference else f"BANK-{str(tx.id)[:8]}",
                notes=f"Reconciled from bank transaction {tx.id}",
                idempotency_key=f"bank-tx:{tx.id}",
            ),
        )
        await set_tenant_context(session, actor.tenant_id)
        tx = await session.scalar(
            select(BankTransaction).where(BankTransaction.id == tx_id).with_for_update()
        )
        assert tx is not None
        tx.reconciled_bill_id = body.bill_id

    tx.status = "reconciled"
    tx.reconciled_at = datetime.now(UTC)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="banking.transaction.reconciled",
        resource_type="bank_transaction",
        resource_id=tx.id,
        payload={
            "invoice_id": str(tx.reconciled_invoice_id) if tx.reconciled_invoice_id else None,
            "bill_id": str(tx.reconciled_bill_id) if tx.reconciled_bill_id else None,
        },
    )
    await session.commit()
    return BankTransactionOut.model_validate(tx)
