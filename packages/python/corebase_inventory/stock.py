"""Inventory stock service — the §30 "receipts/shipments, immutable stock
ledger, threshold events" engine.

THE INVARIANT (INV-18): ``inventory_stock_ledger`` is append-only. The
runtime role holds INSERT/SELECT only (migration 0010 revokes UPDATE/DELETE)
— a correction is a NEW REVERSING ENTRY, never an edit. Balance arithmetic
is a pure SUM of ``direction * quantity`` per (warehouse, product).

Consistency doctrine:
- every ledger append is idempotent at the STORAGE layer: the partial UNIQUE
  index over (source_type, source_id, entry_kind, product_id) admits exactly
  one ledger entry per (producing act, product movement) — a multi-product
  document appends one entry per product line, and a retried act raises
  :class:`StockLedgerError` instead of double-counting (INV-19 discipline;
  REQA-F-1: the pre-fix act-only identity collapsed a document's distinct
  product movements into one false "duplicate" key);
- every mutation — document rows, lines, ledger entries, threshold flags,
  audit records, outbox events — commits in ONE transaction (ADR-0005): a
  failure anywhere rolls back everything, and no event can describe
  uncommitted semantics;
- stock writes take transaction-level advisory locks in canonical order.
  Removals check available stock while holding the lock, so two writers
  cannot use the same units of stock under READ COMMITTED;
- threshold evaluation is ATOMIC with the ledger commit (ADR-0005): after
  the entries are appended, each touched (warehouse, product) policy row is
  re-read FOR UPDATE, and a level crossing emits exactly ONE
  ``inventory.stock.low`` fact event — the event states a COMMITTED
  condition (balance at/below the tenant's declared point), never an intent.
  The ``low_stock_flag`` gives level-reset semantics: the event fires once
  per crossing and re-arms only when the balance rises strictly above the
  point again.
"""

import json
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_business_foundation import NumberingService, NumberSeriesError
from corebase_contracts import Actor
from corebase_core import AuditService, PolicyService, is_unique_violation

from .errors import (
    DocumentNotFoundError,
    DocumentStateError,
    ProductNotFoundError,
    StockError,
    StockLedgerError,
    WarehouseNotFoundError,
)
from .events import emit_inventory_event
from .models import QTY_SCALE
from .quantities import _check_exact_nonnegative, _check_exact_positive

RECEIPT_READ = "corebase.inventory.receipt.read"
RECEIPT_MANAGE = "corebase.inventory.receipt.manage"
SHIPMENT_READ = "corebase.inventory.shipment.read"
SHIPMENT_MANAGE = "corebase.inventory.shipment.manage"

_GRN_DOC_TYPE = "GRN"
_SHIP_DOC_TYPE = "SHIP"
_MAX_LINES = 200

#: Fixed 32-bit halves distinguishing the Inventory stock-lock advisory key
#: space (pg_advisory_xact_lock(int, int)) from any other advisory-key user.
_STOCK_LOCK_HI = 0x5A4F4B49  # 'ZOKI'
_STOCK_LOCK_LO = 0x4E564E54  # 'NVNT'

_LEDGER_COLUMNS = (
    "SELECT id, warehouse_id, product_id, direction, quantity, entry_kind,"
    " source_type, source_id, receipt_id, shipment_id, created_at"
    " FROM inventory_stock_ledger"
)
_TRANSFER_COLUMNS = (
    "SELECT id, company_id, source_warehouse_id, destination_warehouse_id,"
    " transfer_number, note, created_at FROM inventory_transfers"
)
_COUNT_COLUMNS = (
    "SELECT id, warehouse_id, product_id, count_number, previous_quantity, counted_quantity,"
    " counted_quantity - previous_quantity, movement_count, reason, created_at"
    " FROM inventory_stock_counts"
)


def _row_to_ledger(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "warehouse_id": str(r[1]),
        "product_id": str(r[2]),
        "direction": int(r[3]),
        "quantity": str(r[4]),
        "entry_kind": str(r[5]),
        "source_type": str(r[6]),
        "source_id": str(r[7]) if r[7] is not None else None,
        "receipt_id": str(r[8]) if r[8] is not None else None,
        "shipment_id": str(r[9]) if r[9] is not None else None,
        "created_at": str(r[10]),
    }


def _row_to_transfer(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "company_id": str(r[1]),
        "source_warehouse_id": str(r[2]),
        "destination_warehouse_id": str(r[3]),
        "transfer_number": str(r[4]),
        "note": r[5],
        "created_at": str(r[6]),
    }


def _row_to_count(row: Any) -> dict[str, str]:
    keys = (
        "id",
        "warehouse_id",
        "product_id",
        "count_number",
        "previous_quantity",
        "counted_quantity",
        "difference",
        "movement_count",
        "reason",
        "created_at",
    )
    return {key: str(value) for key, value in zip(keys, row, strict=True)}


class StockService:
    """Stock movements against the immutable ledger."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record_count(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Actor,
        actor_id: str,
        warehouse_id: UUID,
        product_id: UUID,
        counted_quantity: Decimal,
        expected_movement_count: int,
        reason: str,
        request_key: UUID,
    ) -> dict[str, Any]:
        """Record an observed count against the ledger snapshot the operator saw."""
        policy.require(SHIPMENT_MANAGE)
        policy.require(RECEIPT_MANAGE)
        counted = _check_exact_nonnegative(counted_quantity, field="counted_quantity")
        if counted < 0:
            raise StockError("A physical count cannot be negative.")
        if type(expected_movement_count) is not int or not 0 <= expected_movement_count < 2**63:
            raise StockError("The stock movement count is invalid. Reload the balance.")
        reason = reason.strip()
        if not reason or len(reason) > 500:
            raise StockError("Enter a reason of up to 500 characters.")

        count_id = await self._lock_document_identity(
            "stock-count", tenant_id, actor_id, request_key
        )
        existing = await self.get_count(count_id)
        if existing is not None:
            if (
                existing["warehouse_id"] != str(warehouse_id)
                or existing["product_id"] != str(product_id)
                or Decimal(existing["counted_quantity"]) != counted
                or int(existing["movement_count"]) != expected_movement_count
                or existing["reason"] != reason
            ):
                raise StockError("This idempotency key was already used for a different count.")
            return {"id": count_id, "number": existing["count_number"], "replayed": True}

        await self._require_active_product(product_id)
        company_id = await self._require_active_warehouse(warehouse_id)
        await self._lock_stock((warehouse_id,), [(product_id, counted)])
        balance, movements = (
            await self._session.execute(
                text(
                    "SELECT COALESCE(SUM(direction * quantity), 0), COUNT(*)"
                    " FROM inventory_stock_ledger WHERE warehouse_id = :wid AND product_id = :pid"
                ),
                {"wid": warehouse_id, "pid": product_id},
            )
        ).one()
        if movements != expected_movement_count:
            raise StockError(
                "Stock moved after this balance was loaded. Reload and review the count."
            )
        # The sum has at most 39 digits even with bigint-many 20-digit movements.
        with localcontext() as context:
            context.prec = 42
            difference = counted - balance
        adjustment = (
            _check_exact_positive(difference.copy_abs(), field="Adjustment quantity")
            if difference
            else None
        )

        numbering = NumberingService(self._session)
        try:
            await numbering.ensure_series(
                tenant_id=tenant_id, company_id=company_id, doc_type="STOCK_COUNT", prefix="CNT"
            )
            _, number = await numbering.allocate(
                tenant_id=tenant_id, company_id=company_id, doc_type="STOCK_COUNT"
            )
        except NumberSeriesError as exc:
            raise StockError(str(exc)) from exc
        await self._session.execute(
            text(
                "INSERT INTO inventory_stock_counts"
                " (id, tenant_id, company_id, warehouse_id, product_id, count_number,"
                " previous_quantity, counted_quantity, movement_count, reason)"
                " VALUES (:id, :tid, :cid, :wid, :pid, :number, :prior, :counted, :moves, :reason)"
            ),
            {
                "id": count_id,
                "tid": tenant_id,
                "cid": company_id,
                "wid": warehouse_id,
                "pid": product_id,
                "number": number,
                "prior": balance,
                "counted": counted,
                "moves": movements,
                "reason": reason,
            },
        )
        if adjustment is not None:
            await self._append_ledger(
                tenant_id=tenant_id,
                warehouse_id=warehouse_id,
                product_id=product_id,
                direction=1 if difference > 0 else -1,
                quantity=adjustment,
                entry_kind="count_adjustment",
                source_type="inventory.stock_count",
                source_id=count_id,
                receipt_id=None,
                shipment_id=None,
                stock_count_id=count_id,
            )
            await self._evaluate_thresholds(
                tenant_id=tenant_id,
                actor=actor,
                warehouse_id=warehouse_id,
                product_ids=[product_id],
            )
        metadata = {
            "count_number": number,
            "warehouse_id": str(warehouse_id),
            "product_id": str(product_id),
            "previous_quantity": str(balance),
            "counted_quantity": str(counted),
            "difference": str(difference),
        }
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.stock_count_recorded",
            resource_type="inventory_stock_count",
            resource_id=str(count_id),
            context=metadata,
        )
        await emit_inventory_event(
            self._session,
            name="inventory.stock.counted",
            tenant_id=tenant_id,
            actor=actor,
            company_id=company_id,
            payload={**metadata, "stock_count_id": str(count_id)},
        )
        return {"id": count_id, "number": number}

    async def get_count(self, count_id: UUID) -> dict[str, str] | None:
        row = (
            await self._session.execute(
                text(f"{_COUNT_COLUMNS} WHERE id = :id"),
                {"id": count_id},
            )
        ).first()
        return _row_to_count(row) if row is not None else None

    async def list_counts(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, str]]:
        rows = (
            await self._session.execute(
                text(
                    f"{_COUNT_COLUMNS}"
                    " ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset"
                ),
                {"limit": min(max(limit, 1), 200), "offset": max(offset, 0)},
            )
        ).all()
        return [_row_to_count(row) for row in rows]

    async def transfer(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Actor,
        actor_id: str,
        source_warehouse_id: UUID,
        destination_warehouse_id: UUID,
        lines: list[dict[str, Any]],
        request_key: UUID,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Move stock between two warehouses in the same company."""
        policy.require(SHIPMENT_MANAGE)
        policy.require(RECEIPT_MANAGE)
        if source_warehouse_id == destination_warehouse_id:
            raise StockError("Choose two different warehouses.")
        note = (note or "").strip() or None
        if note is not None and len(note) > 500:
            raise StockError("Transfer note must be at most 500 characters.")
        transfer_id = await self._lock_document_identity(
            "transfer", tenant_id, actor_id, request_key
        )
        existing = await self.get_transfer(transfer_id)
        if existing is not None:
            stored = {
                UUID(line["product_id"]): Decimal(line["quantity"]) for line in existing["lines"]
            }
            if (
                existing["source_warehouse_id"] != str(source_warehouse_id)
                or existing["destination_warehouse_id"] != str(destination_warehouse_id)
                or existing["note"] != note
                or stored != dict(_validated_quantities(lines))
            ):
                raise StockError("This idempotency key was already used for a different transfer.")
            return {"id": transfer_id, "number": existing["transfer_number"], "replayed": True}

        checked = await self._check_lines(lines)
        warehouses = tuple(sorted((source_warehouse_id, destination_warehouse_id)))
        company_id = await self._require_active_warehouse(warehouses[0])
        if await self._require_active_warehouse(warehouses[1]) != company_id:
            raise StockError("Choose warehouses in the same company.")
        await self._lock_stock(warehouses, checked)
        for product_id, quantity in checked:
            if await self._balance(source_warehouse_id, product_id) < quantity:
                raise StockError("Insufficient stock in the source warehouse.")

        numbering = NumberingService(self._session)
        try:
            await numbering.ensure_series(
                tenant_id=tenant_id, company_id=company_id, doc_type="TRANSFER", prefix="TRF"
            )
            _, number = await numbering.allocate(
                tenant_id=tenant_id, company_id=company_id, doc_type="TRANSFER"
            )
        except NumberSeriesError as exc:
            raise StockError(str(exc)) from exc

        await self._session.execute(
            text(
                "INSERT INTO inventory_transfers"
                " (id, tenant_id, company_id, source_warehouse_id, destination_warehouse_id,"
                " transfer_number, note) VALUES (:id, :tid, :cid, :source, :dest, :number, :note)"
            ),
            {
                "id": transfer_id,
                "tid": tenant_id,
                "cid": company_id,
                "source": source_warehouse_id,
                "dest": destination_warehouse_id,
                "number": number,
                "note": note,
            },
        )
        for product_id, quantity in checked:
            for warehouse_id, direction, kind in (
                (source_warehouse_id, -1, "transfer_out"),
                (destination_warehouse_id, 1, "transfer_in"),
            ):
                await self._append_ledger(
                    tenant_id=tenant_id,
                    warehouse_id=warehouse_id,
                    product_id=product_id,
                    direction=direction,
                    quantity=quantity,
                    entry_kind=kind,
                    source_type="inventory.transfer",
                    source_id=transfer_id,
                    receipt_id=None,
                    shipment_id=None,
                    transfer_id=transfer_id,
                )
        for warehouse_id in warehouses:
            await self._evaluate_thresholds(
                tenant_id=tenant_id,
                actor=actor,
                warehouse_id=warehouse_id,
                product_ids=[product_id for product_id, _ in checked],
            )
        context = {
            "transfer_number": number,
            "source_warehouse_id": str(source_warehouse_id),
            "destination_warehouse_id": str(destination_warehouse_id),
            "company_id": str(company_id),
        }
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.transfer_completed",
            resource_type="inventory_transfer",
            resource_id=str(transfer_id),
            context=context,
        )
        await emit_inventory_event(
            self._session,
            name="inventory.transfer.completed",
            tenant_id=tenant_id,
            actor=actor,
            company_id=company_id,
            payload={**context, "transfer_id": str(transfer_id), "line_count": len(checked)},
        )
        return {"id": transfer_id, "number": number}

    async def get_transfer(self, transfer_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(f"{_TRANSFER_COLUMNS} WHERE id = :id"), {"id": transfer_id}
            )
        ).first()
        if row is None:
            return None
        lines = (
            await self._session.execute(
                text(
                    "SELECT product_id, quantity FROM inventory_stock_ledger"
                    " WHERE transfer_id = :id AND entry_kind = 'transfer_out' ORDER BY product_id"
                ),
                {"id": transfer_id},
            )
        ).all()
        return {
            **_row_to_transfer(row),
            "lines": [
                {"product_id": str(product_id), "quantity": str(quantity)}
                for product_id, quantity in lines
            ],
        }

    async def list_transfers(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    f"{_TRANSFER_COLUMNS}"
                    " ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset"
                ),
                {"limit": min(max(limit, 1), 200), "offset": max(offset, 0)},
            )
        ).all()
        return [_row_to_transfer(row) for row in rows]

    # -- receiving -----------------------------------------------------------

    async def receive(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Actor,
        actor_id: str,
        warehouse_id: UUID,
        company_id: UUID | None = None,
        lines: list[dict[str, Any]],
        owner_user_id: UUID | None = None,
        request_key: UUID | None = None,
        receipt_id: UUID | None = None,
    ) -> dict[str, Any]:
        """Receive goods INTO the warehouse: numbered document + ledger
        entries + threshold evaluation + audit + outbox event, all in the
        caller's transaction. A trusted caller supplying a receipt ID owns
        serialization and replay for that identity."""
        policy.require(RECEIPT_MANAGE)
        receipt_id, replay = await self._creation_identity(
            kind="receipt",
            tenant_id=tenant_id,
            actor_id=actor_id,
            request_key=request_key,
            warehouse_id=warehouse_id,
            company_id=company_id,
            owner_user_id=owner_user_id,
            lines=lines,
            document_id=receipt_id,
        )
        if replay is not None:
            return replay
        checked = await self._check_lines(lines)
        stored_company = await self._require_active_warehouse(warehouse_id)
        if company_id is not None and company_id != stored_company:
            raise StockError("The warehouse belongs to a different company.")
        company_id = stored_company
        await self._lock_stock((warehouse_id,), checked)

        # Number allocation commits atomically with the receive act.
        try:
            await NumberingService(self._session).ensure_series(
                tenant_id=tenant_id, company_id=company_id, doc_type=_GRN_DOC_TYPE, prefix="GRN"
            )
            _series_id, number = await NumberingService(self._session).allocate(
                tenant_id=tenant_id,
                company_id=company_id,
                doc_type=_GRN_DOC_TYPE,
            )
        except NumberSeriesError as exc:
            raise StockError(str(exc)) from exc

        await self._session.execute(
            text(
                "INSERT INTO inventory_receipts"
                " (id, tenant_id, warehouse_id, company_id, owner_user_id,"
                " receipt_number, status, received_at)"
                " VALUES (:id, :tid, :wid, :cid, :oid, :num, 'received', NOW())"
            ),
            {
                "id": str(receipt_id),
                "tid": str(tenant_id),
                "wid": str(warehouse_id),
                "cid": str(company_id),
                "oid": str(owner_user_id) if owner_user_id else None,
                "num": number,
            },
        )
        for product_id, quantity in checked:
            await self._session.execute(
                text(
                    "INSERT INTO inventory_receipt_lines"
                    " (id, tenant_id, receipt_id, product_id, quantity)"
                    " VALUES (:id, :tid, :rid, :pid, :qty)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "rid": str(receipt_id),
                    "pid": str(product_id),
                    "qty": str(quantity),
                },
            )
            await self._append_ledger(
                tenant_id=tenant_id,
                warehouse_id=warehouse_id,
                product_id=product_id,
                direction=1,
                quantity=quantity,
                entry_kind="receipt",
                source_type="inventory.receipt",
                source_id=receipt_id,
                receipt_id=receipt_id,
                shipment_id=None,
            )
        await self._evaluate_thresholds(
            tenant_id=tenant_id,
            actor=actor,
            warehouse_id=warehouse_id,
            product_ids=[pid for pid, _q in checked],
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.receipt_received",
            resource_type="inventory_receipt",
            resource_id=str(receipt_id),
            context={
                "receipt_number": number,
                "warehouse_id": str(warehouse_id),
                "line_count": str(len(checked)),
            },
        )
        await emit_inventory_event(
            self._session,
            name="inventory.receipt.received",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "receipt_id": str(receipt_id),
                "receipt_number": number,
                "warehouse_id": str(warehouse_id),
                "line_count": len(checked),
            },
            company_id=company_id,
        )
        return {"receipt_id": receipt_id, "receipt_number": number}

    async def cancel_receipt(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Actor,
        actor_id: str,
        receipt_id: UUID,
    ) -> None:
        """Cancel a RECEIVED receipt: reversal entries (negative), never an
        edit of the original entries (INV-18)."""
        policy.require(RECEIPT_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE inventory_receipts SET status = 'cancelled',"
                " cancelled_at = NOW() WHERE id = :rid AND status = 'received'"
            ),
            {"rid": str(receipt_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status, warehouse_id FROM inventory_receipts WHERE id = :rid"),
                    {"rid": str(receipt_id)},
                )
            ).first()
            if existing is None:
                raise DocumentNotFoundError("receipt not found")
            raise DocumentStateError(f"receipt is already {existing[0]}")
        warehouse_id, lines = await self._receipt_lines(receipt_id)
        # The reversal REMOVES the received stock — it is availability-guarded
        # exactly like a shipment (a concurrent shipment of the same stock
        # must not be able to drive the balance negative).
        await self._lock_stock((warehouse_id,), lines)
        for product_id, quantity in lines:
            balance = await self._balance(UUID(str(warehouse_id)), product_id)
            if balance < quantity:
                raise StockError(
                    f"insufficient stock to cancel receipt for product"
                    f" {product_id}: balance {balance}, reversal {quantity}"
                )
        for product_id, quantity in lines:
            await self._append_ledger(
                tenant_id=tenant_id,
                warehouse_id=UUID(str(warehouse_id)),
                product_id=product_id,
                direction=-1,
                quantity=quantity,
                entry_kind="receipt_reversal",
                source_type="inventory.receipt",
                source_id=receipt_id,
                receipt_id=receipt_id,
                shipment_id=None,
            )
        await self._evaluate_thresholds(
            tenant_id=tenant_id,
            actor=actor,
            warehouse_id=UUID(str(warehouse_id)),
            product_ids=[pid for pid, _q in lines],
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.receipt_cancelled",
            resource_type="inventory_receipt",
            resource_id=str(receipt_id),
            context={"reversal_entries": str(len(lines))},
        )
        await emit_inventory_event(
            self._session,
            name="inventory.receipt.cancelled",
            tenant_id=tenant_id,
            actor=actor,
            payload={"receipt_id": str(receipt_id), "reversal_entries": len(lines)},
        )

    # -- shipping ------------------------------------------------------------

    async def ship(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Actor,
        actor_id: str,
        warehouse_id: UUID,
        company_id: UUID | None = None,
        lines: list[dict[str, Any]],
        owner_user_id: UUID | None = None,
        request_key: UUID | None = None,
        shipment_id: UUID | None = None,
    ) -> dict[str, Any]:
        """Ship goods OUT of the warehouse: availability-guarded (the balance
        can never go negative), numbered document + NEGATIVE ledger entries.
        A trusted caller supplying a shipment ID owns serialization and replay."""
        policy.require(SHIPMENT_MANAGE)
        shipment_id, replay = await self._creation_identity(
            kind="shipment",
            tenant_id=tenant_id,
            actor_id=actor_id,
            request_key=request_key,
            warehouse_id=warehouse_id,
            company_id=company_id,
            owner_user_id=owner_user_id,
            lines=lines,
            document_id=shipment_id,
        )
        if replay is not None:
            return replay
        checked = await self._check_lines(lines)
        stored_company = await self._require_active_warehouse(warehouse_id)
        if company_id is not None and company_id != stored_company:
            raise StockError("The warehouse belongs to a different company.")
        company_id = stored_company

        # Availability guard INSIDE the transaction, serialized by the
        # per-(warehouse, product) advisory locks: each removal pair takes
        # the lock BEFORE reading the balance, so a concurrent removal of the
        # same stock cannot interleave between this guard's read and the
        # ledger append (the lock is held until commit/rollback — the append
        # itself commits inside the same transaction).
        await self._lock_stock((warehouse_id,), checked)
        for product_id, quantity in checked:
            balance = await self._balance(warehouse_id, product_id)
            if balance < quantity:
                raise StockError(
                    f"insufficient stock for product {product_id}:"
                    f" balance {balance}, requested {quantity}"
                )

        try:
            await NumberingService(self._session).ensure_series(
                tenant_id=tenant_id, company_id=company_id, doc_type=_SHIP_DOC_TYPE, prefix="SHIP"
            )
            _series_id, number = await NumberingService(self._session).allocate(
                tenant_id=tenant_id,
                company_id=company_id,
                doc_type=_SHIP_DOC_TYPE,
            )
        except NumberSeriesError as exc:
            raise StockError(str(exc)) from exc

        await self._session.execute(
            text(
                "INSERT INTO inventory_shipments"
                " (id, tenant_id, warehouse_id, company_id, owner_user_id,"
                " shipment_number, status, shipped_at)"
                " VALUES (:id, :tid, :wid, :cid, :oid, :num, 'shipped', NOW())"
            ),
            {
                "id": str(shipment_id),
                "tid": str(tenant_id),
                "wid": str(warehouse_id),
                "cid": str(company_id),
                "oid": str(owner_user_id) if owner_user_id else None,
                "num": number,
            },
        )
        for product_id, quantity in checked:
            await self._session.execute(
                text(
                    "INSERT INTO inventory_shipment_lines"
                    " (id, tenant_id, shipment_id, product_id, quantity)"
                    " VALUES (:id, :tid, :sid, :pid, :qty)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "sid": str(shipment_id),
                    "pid": str(product_id),
                    "qty": str(quantity),
                },
            )
            await self._append_ledger(
                tenant_id=tenant_id,
                warehouse_id=warehouse_id,
                product_id=product_id,
                direction=-1,
                quantity=quantity,
                entry_kind="shipment",
                source_type="inventory.shipment",
                source_id=shipment_id,
                receipt_id=None,
                shipment_id=shipment_id,
            )
        await self._evaluate_thresholds(
            tenant_id=tenant_id,
            actor=actor,
            warehouse_id=warehouse_id,
            product_ids=[pid for pid, _q in checked],
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.shipment_shipped",
            resource_type="inventory_shipment",
            resource_id=str(shipment_id),
            context={
                "shipment_number": number,
                "warehouse_id": str(warehouse_id),
                "line_count": str(len(checked)),
            },
        )
        await emit_inventory_event(
            self._session,
            name="inventory.shipment.shipped",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "shipment_id": str(shipment_id),
                "shipment_number": number,
                "warehouse_id": str(warehouse_id),
                "line_count": len(checked),
            },
            company_id=company_id,
        )
        return {"shipment_id": shipment_id, "shipment_number": number}

    async def cancel_shipment(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Actor,
        actor_id: str,
        shipment_id: UUID,
    ) -> None:
        """Cancel a SHIPPED shipment: reversal entries restore the stock."""
        policy.require(SHIPMENT_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE inventory_shipments SET status = 'cancelled',"
                " cancelled_at = NOW() WHERE id = :sid AND status = 'shipped'"
            ),
            {"sid": str(shipment_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status, warehouse_id FROM inventory_shipments WHERE id = :sid"),
                    {"sid": str(shipment_id)},
                )
            ).first()
            if existing is None:
                raise DocumentNotFoundError("shipment not found")
            raise DocumentStateError(f"shipment is already {existing[0]}")
        warehouse_id, lines = await self._shipment_lines(shipment_id)
        await self._lock_stock((warehouse_id,), lines)
        for product_id, quantity in lines:
            await self._append_ledger(
                tenant_id=tenant_id,
                warehouse_id=UUID(str(warehouse_id)),
                product_id=product_id,
                direction=1,
                quantity=quantity,
                entry_kind="shipment_reversal",
                source_type="inventory.shipment",
                source_id=shipment_id,
                receipt_id=None,
                shipment_id=shipment_id,
            )
        await self._evaluate_thresholds(
            tenant_id=tenant_id,
            actor=actor,
            warehouse_id=UUID(str(warehouse_id)),
            product_ids=[pid for pid, _q in lines],
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.shipment_cancelled",
            resource_type="inventory_shipment",
            resource_id=str(shipment_id),
            context={"reversal_entries": str(len(lines))},
        )
        await emit_inventory_event(
            self._session,
            name="inventory.shipment.cancelled",
            tenant_id=tenant_id,
            actor=actor,
            payload={"shipment_id": str(shipment_id), "reversal_entries": len(lines)},
        )

    # -- reads -----------------------------------------------------------------

    async def get_receipt(self, receipt_id: UUID) -> dict[str, Any] | None:
        # NOTE: ``lines`` is list-typed while the sibling keys are str|None;
        # the projection dict is intentionally heterogeneous (dict[str, Any]).
        row = (
            await self._session.execute(
                text(
                    "SELECT id, warehouse_id, company_id, owner_user_id, receipt_number,"
                    " status, received_at, cancelled_at, created_at"
                    " FROM inventory_receipts WHERE id = :rid"
                ),
                {"rid": str(receipt_id)},
            )
        ).first()
        if row is None:
            return None
        result: dict[str, Any] = {
            "id": str(row[0]),
            "warehouse_id": str(row[1]),
            "company_id": str(row[2]),
            "owner_user_id": str(row[3]) if row[3] is not None else None,
            "receipt_number": str(row[4]),
            "status": str(row[5]),
            "received_at": str(row[6]) if row[6] is not None else None,
            "cancelled_at": str(row[7]) if row[7] is not None else None,
            "created_at": str(row[8]),
        }
        result["lines"] = [
            {"product_id": str(pid), "quantity": str(qty)}
            for pid, qty in (await self._receipt_lines(receipt_id))[1]
        ]
        return result

    async def get_shipment(self, shipment_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(
                    "SELECT id, warehouse_id, company_id, owner_user_id, shipment_number,"
                    " status, shipped_at, cancelled_at, created_at"
                    " FROM inventory_shipments WHERE id = :sid"
                ),
                {"sid": str(shipment_id)},
            )
        ).first()
        if row is None:
            return None
        result: dict[str, Any] = {
            "id": str(row[0]),
            "warehouse_id": str(row[1]),
            "company_id": str(row[2]),
            "owner_user_id": str(row[3]) if row[3] is not None else None,
            "shipment_number": str(row[4]),
            "status": str(row[5]),
            "shipped_at": str(row[6]) if row[6] is not None else None,
            "cancelled_at": str(row[7]) if row[7] is not None else None,
            "created_at": str(row[8]),
        }
        result["lines"] = [
            {"product_id": str(pid), "quantity": str(qty)}
            for pid, qty in (await self._shipment_lines(shipment_id))[1]
        ]
        return result

    async def list_receipts(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, warehouse_id, company_id, receipt_number, status,"
                    " received_at, created_at FROM inventory_receipts"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": limit, "offset": offset},
            )
        ).all()
        return [
            {
                "id": str(r[0]),
                "warehouse_id": str(r[1]),
                "company_id": str(r[2]),
                "receipt_number": str(r[3]),
                "status": str(r[4]),
                "received_at": str(r[5]) if r[5] is not None else None,
                "created_at": str(r[6]),
            }
            for r in rows
        ]

    async def list_shipments(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, warehouse_id, company_id, shipment_number, status,"
                    " shipped_at, created_at FROM inventory_shipments"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": limit, "offset": offset},
            )
        ).all()
        return [
            {
                "id": str(r[0]),
                "warehouse_id": str(r[1]),
                "company_id": str(r[2]),
                "shipment_number": str(r[3]),
                "status": str(r[4]),
                "shipped_at": str(r[5]) if r[5] is not None else None,
                "created_at": str(r[6]),
            }
            for r in rows
        ]

    async def stock_levels(
        self,
        warehouse_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
        product_id: UUID | None = None,
        q: str = "",
        include_product: bool = False,
    ) -> list[dict[str, Any]]:
        """Current balance per product in one warehouse (pure SUM)."""
        product_fields = ", p.code, p.name, u.code" if include_product else ""
        product_join = (
            " JOIN inventory_products p ON p.id = l.product_id AND p.tenant_id = l.tenant_id"
            if q or include_product
            else ""
        )
        if include_product:
            product_join += (
                " JOIN units_of_measure u ON u.id = p.unit_of_measure_id"
                " AND u.tenant_id = p.tenant_id"
            )
        search = (
            " AND (strpos(lower(p.code), lower(:q)) > 0 OR strpos(lower(p.name), lower(:q)) > 0)"
            if q
            else ""
        )
        rows = (
            await self._session.execute(
                text(
                    f"SELECT l.product_id, SUM(l.direction * l.quantity), COUNT(*){product_fields}"
                    f" FROM inventory_stock_ledger l{product_join} WHERE l.warehouse_id = :wid"
                    f" AND (CAST(:pid AS uuid) IS NULL OR l.product_id = :pid){search}"
                    f" GROUP BY l.product_id{product_fields}"
                    " ORDER BY l.product_id ASC LIMIT :limit OFFSET :offset"
                ),
                {
                    "wid": str(warehouse_id),
                    "pid": str(product_id) if product_id else None,
                    "limit": min(max(limit, 1), 200),
                    "offset": max(offset, 0),
                    "q": q,
                },
            )
        ).all()
        return [
            {
                "product_id": str(r[0]),
                "balance": str(r[1]),
                "movement_count": str(r[2]),
                **(
                    {"product": {"code": r[3], "name": r[4], "unit_of_measure": r[5]}}
                    if include_product
                    else {}
                ),
            }
            for r in rows
        ]

    async def stock_locations(
        self, product_id: UUID, *, limit: int, offset: int
    ) -> list[dict[str, Any]]:
        """Current balance of a product in each warehouse with ledger history."""
        rows = (
            await self._session.execute(
                text(
                    "SELECT w.id, w.code, w.name, w.deactivated_at,"
                    " SUM(l.direction * l.quantity)"
                    " FROM inventory_warehouses w JOIN inventory_stock_ledger l"
                    " ON l.tenant_id = w.tenant_id AND l.warehouse_id = w.id"
                    " WHERE l.product_id = :pid"
                    " GROUP BY w.id ORDER BY w.code, w.id LIMIT :limit OFFSET :offset"
                ),
                {"pid": product_id, "limit": limit, "offset": offset},
            )
        ).all()
        return [
            {
                "id": str(warehouse_id),
                "code": code,
                "name": name,
                "deactivated_at": deactivated_at.isoformat() if deactivated_at else None,
                "balance": str(balance),
            }
            for warehouse_id, code, name, deactivated_at, balance in rows
        ]

    async def ledger_entries(
        self,
        warehouse_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
        product_id: UUID | None = None,
        newest_first: bool = False,
        source_type: str | None = None,
        created_from: datetime | None = None,
        created_before: datetime | None = None,
    ) -> list[dict[str, Any]]:
        direction = "DESC" if newest_first else "ASC"
        rows = (
            await self._session.execute(
                text(
                    f"{_LEDGER_COLUMNS} WHERE warehouse_id = :wid"
                    " AND (CAST(:pid AS uuid) IS NULL OR product_id = :pid)"
                    " AND (CAST(:source_type AS text) IS NULL OR source_type = :source_type)"
                    " AND (CAST(:from_ts AS timestamptz) IS NULL OR created_at >= :from_ts)"
                    " AND (CAST(:before_ts AS timestamptz) IS NULL OR created_at < :before_ts)"
                    f" ORDER BY created_at {direction}, id {direction} LIMIT :limit OFFSET :offset"
                ),
                {
                    "wid": str(warehouse_id),
                    "pid": product_id,
                    "source_type": source_type,
                    "from_ts": created_from,
                    "before_ts": created_before,
                    "limit": limit,
                    "offset": offset,
                },
            )
        ).all()
        return [_row_to_ledger(r) for r in rows]

    # -- internals --------------------------------------------------------------

    async def _creation_identity(
        self,
        *,
        kind: str,
        tenant_id: UUID,
        actor_id: str,
        request_key: UUID | None,
        warehouse_id: UUID,
        company_id: UUID | None,
        owner_user_id: UUID | None,
        lines: list[dict[str, Any]],
        document_id: UUID | None,
    ) -> tuple[UUID, dict[str, Any] | None]:
        if document_id is not None:
            if request_key is not None:
                raise StockError("Choose one stock document identity.")
            return document_id, None
        if request_key is None:
            return uuid4(), None
        identity = await self._lock_document_identity(kind, tenant_id, actor_id, request_key)
        existing = (
            await self.get_receipt(identity)
            if kind == "receipt"
            else await self.get_shipment(identity)
        )
        if existing is None:
            return identity, None
        requested = dict(_validated_quantities(lines))
        stored = {UUID(line["product_id"]): Decimal(line["quantity"]) for line in existing["lines"]}
        if (
            existing["warehouse_id"] != str(warehouse_id)
            or (company_id is not None and existing["company_id"] != str(company_id))
            or existing["owner_user_id"] != (str(owner_user_id) if owner_user_id else None)
            or requested != stored
        ):
            raise StockError(
                "This idempotency key was already used for a different stock movement."
            )
        return identity, {
            f"{kind}_id": identity,
            f"{kind}_number": existing[f"{kind}_number"],
            "replayed": True,
        }

    async def _lock_document_identity(
        self, kind: str, tenant_id: UUID, actor_id: str, request_key: UUID
    ) -> UUID:
        if not isinstance(request_key, UUID):
            raise StockError("Idempotency key must be a UUID.")
        # This namespace/version is permanent. Identity survives retries and
        # cancellation without a cache, TTL or a client-selected resource ID.
        identity = uuid5(
            NAMESPACE_URL,
            json.dumps(
                ["corebase.inventory.create.v1", kind, str(tenant_id), actor_id, str(request_key)],
                separators=(",", ":"),
            ),
        )
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": str(identity)},
        )
        return identity

    async def _require_active_warehouse(self, warehouse_id: UUID) -> UUID:
        row = (
            await self._session.execute(
                text(
                    "SELECT company_id FROM inventory_warehouses "
                    "WHERE id = :wid AND deactivated_at IS NULL FOR SHARE"
                ),
                {"wid": str(warehouse_id)},
            )
        ).first()
        if row is None:
            raise WarehouseNotFoundError("referenced warehouse not found in this tenant")
        return UUID(str(row[0]))

    async def _lock_stock(
        self, warehouse_ids: tuple[UUID, ...], lines: list[tuple[UUID, Decimal]]
    ) -> None:
        """Serialize all writes to each warehouse/product balance until commit."""
        keys = {
            (
                (_STOCK_LOCK_HI ^ warehouse_id.int) & 0x7FFFFFFF,
                (_STOCK_LOCK_LO ^ product_id.int) & 0x7FFFFFFF,
            )
            for warehouse_id in warehouse_ids
            for product_id, _quantity in lines
        }
        # Sort the actual lock keys so even a collision has one global order.
        for high, low in sorted(keys):
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(:high, :low)"), {"high": high, "low": low}
            )

    async def _append_ledger(
        self,
        *,
        tenant_id: UUID,
        warehouse_id: UUID,
        product_id: UUID,
        direction: int,
        quantity: Decimal,
        entry_kind: str,
        source_type: str,
        source_id: UUID,
        receipt_id: UUID | None,
        shipment_id: UUID | None,
        transfer_id: UUID | None = None,
        stock_count_id: UUID | None = None,
    ) -> None:
        """Append ONE immutable ledger entry (idempotency-guarded).

        The ledger-entry identity is (source_type, source_id, entry_kind,
        product_id) — one entry per (producing act, product movement); a
        multi-product document appends one entry per product line. The
        partial UNIQUE index (migration 0010) is the storage-layer
        backstop: the pre-check keeps the error a controlled domain one; the
        unique-violation translation covers the interleaving race.
        """
        dup = (
            await self._session.execute(
                text(
                    "SELECT 1 FROM inventory_stock_ledger"
                    " WHERE source_type = :st AND source_id = :sid"
                    " AND entry_kind = :ek AND product_id = :pid"
                ),
                {
                    "st": source_type,
                    "sid": str(source_id),
                    "ek": entry_kind,
                    "pid": str(product_id),
                },
            )
        ).first()
        if dup is not None:
            raise StockLedgerError(
                f"stock movement already recorded for {source_type}/{entry_kind}"
            )
        try:
            await self._session.execute(
                text(
                    "INSERT INTO inventory_stock_ledger"
                    " (id, tenant_id, warehouse_id, product_id, direction, quantity,"
                    " entry_kind, source_type, source_id, receipt_id, shipment_id,"
                    " transfer_id, stock_count_id)"
                    " VALUES (:id, :tid, :wid, :pid, :dir, :qty, :ek, :st, :sid,"
                    " :rid, :shid, :trid, :count_id)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "wid": str(warehouse_id),
                    "pid": str(product_id),
                    "dir": direction,
                    "qty": str(quantity),
                    "ek": entry_kind,
                    "st": source_type,
                    "sid": str(source_id),
                    "rid": str(receipt_id) if receipt_id else None,
                    "shid": str(shipment_id) if shipment_id else None,
                    "trid": str(transfer_id) if transfer_id else None,
                    "count_id": str(stock_count_id) if stock_count_id else None,
                },
            )
        except Exception as exc:
            if is_unique_violation(exc):
                raise StockLedgerError(
                    f"stock movement already recorded for {source_type}/{entry_kind}"
                ) from exc
            raise

    async def _balance(self, warehouse_id: UUID, product_id: UUID) -> Decimal:
        row = (
            await self._session.execute(
                text(
                    "SELECT COALESCE(SUM(direction * quantity), 0)"
                    " FROM inventory_stock_ledger"
                    " WHERE warehouse_id = :wid AND product_id = :pid"
                ),
                {"wid": str(warehouse_id), "pid": str(product_id)},
            )
        ).first()
        assert row is not None  # aggregate SELECT always yields exactly one row
        return Decimal(str(row[0]))

    async def _evaluate_thresholds(
        self,
        *,
        tenant_id: UUID,
        actor: Actor,
        warehouse_id: UUID,
        product_ids: list[UUID],
    ) -> None:
        """Atomic level-crossing evaluation (§30 "threshold events").

        For each touched product: re-read the policy FOR UPDATE, compute the
        committed balance, and fire/clear the flag exactly once per crossing.
        The low event is a FACT about the committed balance — never an intent.
        """
        for product_id in dict.fromkeys(product_ids):  # dedupe, keep order
            policy_row = (
                await self._session.execute(
                    text(
                        "SELECT id, reorder_point, low_stock_flag"
                        " FROM inventory_reorder_policies"
                        " WHERE warehouse_id = :wid AND product_id = :pid"
                        " FOR UPDATE"
                    ),
                    {"wid": str(warehouse_id), "pid": str(product_id)},
                )
            ).first()
            if policy_row is None:
                continue
            policy_id, reorder_point, flag = policy_row
            balance = await self._balance(warehouse_id, product_id)
            point = Decimal(str(reorder_point))
            if balance <= point and not bool(flag):
                await self._session.execute(
                    text(
                        "UPDATE inventory_reorder_policies SET low_stock_flag = true WHERE id = :id"
                    ),
                    {"id": str(policy_id)},
                )
                await emit_inventory_event(
                    self._session,
                    name="inventory.stock.low",
                    tenant_id=tenant_id,
                    actor=actor,
                    payload={
                        "warehouse_id": str(warehouse_id),
                        "product_id": str(product_id),
                        "balance": str(balance),
                        "reorder_point": str(point),
                    },
                )
            elif balance > point and bool(flag):
                await self._session.execute(
                    text(
                        "UPDATE inventory_reorder_policies SET low_stock_flag = false"
                        " WHERE id = :id"
                    ),
                    {"id": str(policy_id)},
                )

    async def _receipt_lines(self, receipt_id: UUID) -> tuple[UUID, list[tuple[UUID, Decimal]]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT warehouse_id, product_id, quantity FROM inventory_receipts"
                    " r JOIN inventory_receipt_lines l ON l.receipt_id = r.id"
                    " WHERE r.id = :rid ORDER BY l.created_at ASC, l.id ASC"
                ),
                {"rid": str(receipt_id)},
            )
        ).all()
        if not rows:
            raise DocumentNotFoundError("receipt not found")
        warehouse_id = UUID(str(rows[0][0]))
        return warehouse_id, [(UUID(str(r[1])), Decimal(str(r[2]))) for r in rows]

    async def _shipment_lines(self, shipment_id: UUID) -> tuple[UUID, list[tuple[UUID, Decimal]]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT warehouse_id, product_id, quantity FROM inventory_shipments"
                    " s JOIN inventory_shipment_lines l ON l.shipment_id = s.id"
                    " WHERE s.id = :sid ORDER BY l.created_at ASC, l.id ASC"
                ),
                {"sid": str(shipment_id)},
            )
        ).all()
        if not rows:
            raise DocumentNotFoundError("shipment not found")
        warehouse_id = UUID(str(rows[0][0]))
        return warehouse_id, [(UUID(str(r[1])), Decimal(str(r[2]))) for r in rows]

    async def _check_lines(self, lines: list[dict[str, Any]]) -> list[tuple[UUID, Decimal]]:
        checked = _validated_quantities(lines)
        for product_id, _quantity in checked:
            await self._require_active_product(product_id)
        return checked

    async def _require_active_product(self, product_id: UUID) -> None:
        row = (
            await self._session.execute(
                text("SELECT 1 FROM inventory_products WHERE id=:pid AND deactivated_at IS NULL"),
                {"pid": str(product_id)},
            )
        ).first()
        if row is None:
            raise ProductNotFoundError("referenced product not found in this tenant")


def _validated_quantities(lines: list[dict[str, Any]]) -> list[tuple[UUID, Decimal]]:
    """Validate document lines: exact positive quantities, unique
    products, no duplicate products (one ledger movement per product —
    the balance guard and reversal arithmetic stay line-exact)."""
    if not lines:
        raise StockError("at least one line is required")
    if len(lines) > _MAX_LINES:
        raise StockError(f"at most {_MAX_LINES} lines are allowed")
    checked: list[tuple[UUID, Decimal]] = []
    seen: set[UUID] = set()
    for line in lines:
        product_id = line.get("product_id")
        if not isinstance(product_id, UUID):
            raise StockError("line product_id must be a UUID")
        if product_id in seen:
            raise StockError("duplicate product on document lines")
        seen.add(product_id)
        raw = line.get("quantity")
        if isinstance(raw, bool | float) or not isinstance(raw, str | Decimal):
            # One consistent authority for quantities (QA-F-LOW-1): the
            # exact-decimal primitive contract holds at the service
            # boundary too — bool/float are rejected BEFORE any
            # str()/Decimal() conversion could launder them; strings
            # are accepted as the canonical textual representation and
            # validated by the primitive (never float-rounded).
            raise StockError("quantity must be an exact Decimal (no floats)")
        try:
            parsed = raw if isinstance(raw, Decimal) else Decimal(raw)
        except InvalidOperation as exc:
            raise StockError("quantity must be an exact decimal") from exc
        quantity = _check_exact_positive(parsed, field="quantity")
        exponent = quantity.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -QTY_SCALE:  # pragma: no cover
            raise StockError("quantity scale violated")
        checked.append((product_id, quantity))
    return checked


__all__ = [
    "RECEIPT_MANAGE",
    "RECEIPT_READ",
    "SHIPMENT_MANAGE",
    "SHIPMENT_READ",
    "StockService",
]
