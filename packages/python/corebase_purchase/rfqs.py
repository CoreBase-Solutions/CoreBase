"""Purchase RFQ service — §30 Purchase row ("RFQ").

A request for quotation is anchored to a vendor Party with exact-decimal
optional target prices (INV-09). Lifecycle is explicit and one-way:
``draft → sent → awarded`` (plus ``cancelled`` from draft/sent), CHECK-
enforced in migration 0009, not just code. The award is performed by
:meth:`PurchaseOrderService.create_order`, which records provenance on BOTH
sides inside ONE transaction: the PO row and the RFQ's award markers commit
atomically, so an award race cannot double-award (the second writer violates
the RFQ-status pairing CHECK / its own UPDATE guard) and a rollback cannot
half-award. Award semantics mirror the Sales quote conversion precedent.
"""

from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

from .create_identity import lock_create_id, saved_line_values
from .events import emit_purchase_event
from .pricing import _check_currency, validate_purchase_input

RFQ_READ = "corebase.purchase.rfq.read"
RFQ_MANAGE = "corebase.purchase.rfq.manage"

_MAX_TEXT = 300


class RFQError(ValueError):
    """An RFQ request violates the Purchase RFQ contract."""


class RFQNotFoundError(RFQError):
    """Referenced RFQ is invisible in this tenant (no cross-tenant oracle)."""


class RFQStateError(RFQError):
    """The RFQ is not in the state the request requires (409 semantics)."""


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise RFQError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise RFQError(f"{field} exceeds {max_length} characters")
    return value


def _parse_exact(raw: object, *, field: str) -> Decimal:
    """Parse a line amount: exact decimal string or Decimal — never float.

    Hostile-input boundary (M-NEW discipline): the type contract is enforced
    HERE with the same predicate the exactness validator applies, so a bool
    or float can never smuggle non-exact input through.
    """
    if isinstance(raw, bool | float) or not isinstance(raw, str | Decimal):
        raise RFQError(f"line {field} must be an exact decimal string or Decimal")
    if isinstance(raw, str):
        try:
            value = Decimal(raw)
        except (InvalidOperation, ValueError) as exc:
            raise RFQError(f"line {field} must be a decimal string") from exc
    else:
        value = raw
    if not value.is_finite():
        raise RFQError(f"line {field} must be finite")
    return value


def check_rfq_line(line: dict[str, Any]) -> dict[str, Any]:
    """Validate one RFQ line (shared by create and award paths).

    Accepts exact decimal STRINGS (the API boundary normalizes to these)
    or Decimals (direct service use). Floats/bools are rejected — INV-09.
    ``target_price`` may be absent/None (ask without a number).
    """
    product_code = line.get("product_code")
    if not isinstance(product_code, str):
        raise RFQError("line product_code must be a string")
    product_code = _check_text(product_code, field="product_code", max_length=100)
    uom = line.get("unit_of_measure")
    if not isinstance(uom, str):
        raise RFQError("line unit_of_measure must be a string")
    uom = _check_text(uom, field="unit_of_measure", max_length=50)
    quantity = _parse_exact(line.get("quantity"), field="quantity")
    raw_price = line.get("unit_price")
    if raw_price is None:
        return {
            "product_code": product_code,
            "unit_of_measure": uom,
            "quantity": validate_purchase_input(Decimal("1"), quantity)[1],
            "target_price": None,
        }
    target = _parse_exact(raw_price, field="target_price")
    checked_price, checked_qty = validate_purchase_input(target, quantity)
    return {
        "product_code": product_code,
        "unit_of_measure": uom,
        "quantity": checked_qty,
        "target_price": checked_price,
    }


_RFQ_COLUMNS = (
    "SELECT id, vendor_party_id, owner_user_id, currency, status,"
    " awarded_order_id, awarded_at, created_at FROM purchase_rfqs"
)


def _row_to_dict(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "vendor_party_id": str(r[1]),
        "owner_user_id": str(r[2]) if r[2] is not None else None,
        "currency": str(r[3]),
        "status": str(r[4]),
        "awarded_order_id": str(r[5]) if r[5] is not None else None,
        "awarded_at": str(r[6]) if r[6] is not None else None,
        "created_at": str(r[7]),
    }


class PurchaseRFQService:
    """RFQ capture with exact-decimal optional target prices."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _require_active_vendor_party(self, party_id: UUID) -> None:
        active = (
            await self._session.execute(
                text(
                    "SELECT 1 FROM purchase_vendors v JOIN parties p "
                    "ON p.id=v.party_id AND p.tenant_id=v.tenant_id "
                    "WHERE v.party_id = :pid AND v.deactivated_at IS NULL "
                    "AND p.deactivated_at IS NULL"
                ),
                {"pid": str(party_id)},
            )
        ).first()
        if active is None:
            raise RFQError("referenced vendor not found in this tenant")

    async def create_rfq(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        vendor_party_id: UUID,
        currency: str,
        owner_user_id: UUID | None = None,
        lines: list[dict[str, Any]] | None = None,
        request_key: UUID | None = None,
    ) -> UUID:
        """Create a draft RFQ with optional priced lines in the same tx."""
        _require(policy, RFQ_MANAGE)
        currency = _check_currency(currency)
        checked_lines = [check_rfq_line(line) for line in (lines or [])]
        rfq_id = uuid4()
        if request_key is not None:
            rfq_id = await lock_create_id(self._session, "rfq", tenant_id, actor_id, request_key)
            existing = await self.get_rfq(rfq_id)
            if existing is not None:
                if (
                    existing["vendor_party_id"] != str(vendor_party_id)
                    or existing["owner_user_id"] != (str(owner_user_id) if owner_user_id else None)
                    or existing["currency"] != currency
                    or existing["lines"] != saved_line_values(checked_lines)
                ):
                    raise RFQError(
                        "This save request belongs to a different request for quotation."
                    )
                return rfq_id
        await self._require_active_vendor_party(vendor_party_id)
        await self._session.execute(
            text(
                "INSERT INTO purchase_rfqs (id, tenant_id, vendor_party_id,"
                " owner_user_id, currency, status)"
                " VALUES (:id, :tid, :pid, :oid, :ccy, 'draft')"
            ),
            {
                "id": str(rfq_id),
                "tid": str(tenant_id),
                "pid": str(vendor_party_id),
                "oid": str(owner_user_id) if owner_user_id else None,
                "ccy": currency,
            },
        )
        for position, line in enumerate(checked_lines, start=1):
            await self._session.execute(
                text(
                    "INSERT INTO purchase_rfq_lines"
                    " (id, tenant_id, rfq_id, product_code, unit_of_measure,"
                    " quantity, target_price, position)"
                    " VALUES (:id, :tid, :rid, :pc, :uom, :qty, :price, :position)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "rid": str(rfq_id),
                    "position": position,
                    "pc": line["product_code"],
                    "uom": line["unit_of_measure"],
                    "qty": line["quantity"],
                    "price": line["target_price"],
                },
            )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.rfq_created",
            resource_type="purchase_rfq",
            resource_id=str(rfq_id),
            context={
                "vendor_party_id": str(vendor_party_id),
                "line_count": str(len(checked_lines)),
            },
        )
        await emit_purchase_event(
            self._session,
            name="purchase.rfq.created",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "rfq_id": str(rfq_id),
                "vendor_party_id": str(vendor_party_id),
                "line_count": len(checked_lines),
            },
        )
        return rfq_id

    async def send_rfq(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        rfq_id: UUID,
    ) -> None:
        """Draft → sent (one-way; cancelled is the other draft exit)."""
        _require(policy, RFQ_MANAGE)
        result = await self._session.execute(
            text("UPDATE purchase_rfqs SET status = 'sent' WHERE id = :rid AND status = 'draft'"),
            {"rid": str(rfq_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            await self._raise_state(rfq_id, "only draft RFQs can be sent")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.rfq_sent",
            resource_type="purchase_rfq",
            resource_id=str(rfq_id),
        )
        await emit_purchase_event(
            self._session,
            name="purchase.rfq.sent",
            tenant_id=tenant_id,
            actor=actor,
            payload={"rfq_id": str(rfq_id)},
        )

    async def cancel_rfq(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        rfq_id: UUID,
    ) -> None:
        """Cancel a draft or sent RFQ (awarded RFQs are never cancelled)."""
        _require(policy, RFQ_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE purchase_rfqs SET status = 'cancelled'"
                " WHERE id = :rid AND status IN ('draft', 'sent')"
            ),
            {"rid": str(rfq_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            await self._raise_state(rfq_id, "only draft or sent RFQs can be cancelled")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.rfq_cancelled",
            resource_type="purchase_rfq",
            resource_id=str(rfq_id),
        )

    async def _raise_state(self, rfq_id: UUID, message: str) -> None:
        existing = (
            await self._session.execute(
                text("SELECT status FROM purchase_rfqs WHERE id = :rid"),
                {"rid": str(rfq_id)},
            )
        ).first()
        if existing is None:
            raise RFQNotFoundError("RFQ not found")
        raise RFQStateError(f"RFQ is {existing[0]}: {message}")

    async def get_rfq(self, rfq_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(f"{_RFQ_COLUMNS} WHERE id = :rid"), {"rid": str(rfq_id)}
            )
        ).first()
        if row is None:
            return None
        result = _row_to_dict(row)
        result["lines"] = await self._lines(rfq_id)
        return result

    async def list_rfqs(
        self, *, limit: int = 50, offset: int = 0, q: str = "", status: str | None = None
    ) -> list[dict[str, Any]]:
        clauses = []
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if status is not None:
            clauses.append("status = :status")
            params["status"] = status
        if q.strip():
            clauses.append(
                "(strpos(lower(id::text), lower(:q)) > 0 OR EXISTS "
                "(SELECT 1 FROM purchase_rfq_lines l WHERE l.rfq_id=purchase_rfqs.id "
                "AND strpos(lower(l.product_code), lower(:q)) > 0))"
            )
            params["q"] = q.strip()
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        rows = (
            await self._session.execute(
                text(
                    f"{_RFQ_COLUMNS}{where} ORDER BY created_at ASC, id ASC "
                    "LIMIT :limit OFFSET :offset"
                ),
                params,
            )
        ).all()
        return [_row_to_dict(r) for r in rows]

    async def _lines(self, rfq_id: UUID) -> list[dict[str, Any]]:
        """RFQ lines with exact decimal STRINGS (API/out rendering contract;
        internal math re-parses via ``Decimal(str(...))`` — exact either way)."""
        rows = (
            await self._session.execute(
                text(
                    "SELECT product_code, unit_of_measure, quantity, target_price"
                    " FROM purchase_rfq_lines WHERE rfq_id = :rid"
                    " ORDER BY position ASC"
                ),
                {"rid": str(rfq_id)},
            )
        ).all()
        return [
            {
                "product_code": str(r[0]),
                "unit_of_measure": str(r[1]),
                "quantity": str(r[2]),
                "target_price": str(r[3]) if r[3] is not None else None,
            }
            for r in rows
        ]


__all__ = [
    "RFQ_MANAGE",
    "RFQ_READ",
    "PurchaseRFQService",
    "RFQError",
    "RFQNotFoundError",
    "RFQStateError",
    "check_rfq_line",
]
