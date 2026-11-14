"""Purchase order service — §30 Purchase row ("POs, approvals via the Phase 1
primitive").

A purchase order is created standalone or awarded from an RFQ, per acting
fiscal company, and confirmed with the Foundation NumberSeries
(``doc_type="PO"``) — the allocation commits atomically with the confirm
act, so a rollback can never burn a number semantically (an allocated-then-
rolled-back number leaves the ordinary, documented gap).

Approval hook (the §30 exit criterion — "PO approval audited end-to-end"):
confirmation of an order exceeding the approval threshold demands the Phase
1 approvals primitive FIRST: the primitive enforces requester ≠ decider
(SoD) and the ``corebase.purchase.order.manage`` policy check through its
own choke point; Purchase treats the approved request as the confirm
license and audits the linkage on both sides. The governance comparison is
the EXACT authoritative total (M-P4-1) computed in a LOCAL Decimal context
(L-P4-1) — never a lossy display integer.
"""

from decimal import Decimal, localcontext
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_business_foundation import NumberingService, NumberSeriesError
from corebase_contracts import Actor
from corebase_core import AuditService, PolicyService, is_unique_violation

from .create_identity import lock_create_id, saved_line_values
from .events import emit_purchase_event
from .models import MONEY_SCALE
from .pricing import _check_currency
from .rfqs import RFQError, RFQStateError

ORDER_READ = "corebase.purchase.order.read"
ORDER_MANAGE = "corebase.purchase.order.manage"

_DOC_TYPE = "PO"
_MAX_TEXT = 300
_CURRENCY_LENGTH = 3

#: Orders with a total above this many minor units require an approval
#: request decision before confirmation (§30 "approvals via the Phase 1
#: primitive"). A module constant — tenant thresholds are Studio/tenant-
#: configuration territory later; the HOOK mechanism is what Phase 5
#: delivers. Minor unit = 10^-6 currency (the Money persistence scale), an
#: exact domain convention — NOT a "2 decimal places" currency assumption.
APPROVAL_THRESHOLD_MINOR = 1_000_000_000_000  # 1,000,000.000000
#: Exact Decimal view of the SAME threshold — the single source of truth for
#: the governance comparison is derived so the two can never drift (M-P4-1:
#: the approval gate compares EXACT totals, never truncated integers).
APPROVAL_THRESHOLD = Decimal(APPROVAL_THRESHOLD_MINOR).scaleb(-MONEY_SCALE)

#: Precision for the exact authoritative total (L-P4-1): derived from the
#: Purchase domain — 40 significant digits for one line product (two
#: 20-digit operands), 43 for the API-bounded 200-line sum, generous
#: headroom for direct service callers. See ``po_total_exact``.
_EXACT_TOTAL_PRECISION = 64


class OrderError(ValueError):
    """A purchase order request violates the Purchase order contract."""


class OrderNotFoundError(OrderError):
    """Referenced order is invisible in this tenant (no cross-tenant oracle)."""


class OrderStateError(OrderError):
    """The order is not in the state the request requires (409 semantics)."""


class OrderApprovalRequiredError(OrderError):
    """The order exceeds the approval threshold and is not yet approved."""


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise OrderError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise OrderError(f"{field} exceeds {max_length} characters")
    return value


def _line_total_minor(quantity: Decimal, unit_price: Decimal) -> int:
    """DISPLAY total of one line in exact minor units (ROUND_DOWN of the
    exact scale-12 product; M-P4-1 note: per-line truncation DROPS real
    currency dust, so this helper is DISPLAY-ONLY and must never gate
    authorization/governance — see ``po_total_exact``).

    Both operands are already scale-6 Decimals (validated); the product is
    computed on integer minor units exactly, then truncated — the truncation
    is exact because scale(6) x scale(6) leaves scale 12, and the fractional
    part beyond 6 digits is REAL money remainder, deliberately dropped here
    (documented display-total semantics; authoritative amounts stay on the
    lines themselves).
    """
    scaled = (quantity * unit_price).scaleb(MONEY_SCALE)
    return int(scaled.to_integral_value(rounding="ROUND_DOWN"))


def po_total_minor(lines: list[dict[str, Any]]) -> int:
    """DISPLAY total across lines in integer minor units (ROUND_DOWN).

    Display/integration representation ONLY (§5 separation): NOT safe for
    governance — use :func:`po_total_exact` for approval/threshold logic.
    """
    return sum(
        _line_total_minor(Decimal(str(line["quantity"])), Decimal(str(line["unit_price"])))
        for line in lines
    )


def po_total_exact(lines: list[dict[str, Any]]) -> Decimal:
    """AUTHORITATIVE exact order total in currency units (M-P4-1 fix).

    Sum of exact scale-12 line products (quantity x unit_price, both
    validated scale-6 Decimals) — NO truncation, rounding, or context
    sensitivity. This is the value the approval-governance comparison MUST
    use (§4 safety property: ``exact_total > threshold`` can never be
    evaluated as "not above threshold" by any representation loss). Display
    totals remain a separate concern (:func:`po_total_minor`).

    L-P4-1 hardening: the multiplication and accumulation run in a LOCAL
    context with precision mathematically derived from the Purchase domain,
    so a hostile AMBIENT Decimal context can never round the authoritative
    total (the Sales precedent, applied to Purchase bounds):

    - quantity / unit_price: validated scale-6 with <= 14 integer digits
      (NUMERIC(20,6) capacity) -> at most 20 significant digits each;
    - one product: at most 20 + 20 = 40 significant digits;
    - the governed API domain sums <= 200 lines -> at most 43 significant
      digits; 64 leaves practical headroom for direct service callers
      (> 10**21 maximum-value lines) without touching process-wide state.

    At that precision no valid-domain operation ever rounds, so the result
    is the mathematically exact sum regardless of the caller's context.
    """
    total = Decimal(0)
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, _EXACT_TOTAL_PRECISION)
        for line in lines:
            total += Decimal(str(line["quantity"])) * Decimal(str(line["unit_price"]))
    return total


_ORDER_COLUMNS = (
    "SELECT id, vendor_party_id, rfq_id, company_id, owner_user_id,"
    " po_number, currency, status, confirmed_at, cancelled_at,"
    " created_at, received_at, receipt_note, draft_version FROM purchase_orders"
)


def _row_to_dict(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "vendor_party_id": str(r[1]),
        "rfq_id": str(r[2]) if r[2] is not None else None,
        "company_id": str(r[3]),
        "owner_user_id": str(r[4]) if r[4] is not None else None,
        "po_number": str(r[5]) if r[5] is not None else None,
        "currency": str(r[6]),
        "status": str(r[7]),
        "confirmed_at": str(r[8]) if r[8] is not None else None,
        "cancelled_at": str(r[9]) if r[9] is not None else None,
        "created_at": str(r[10]),
        "received_at": str(r[11]) if r[11] is not None else None,
        "receipt_note": str(r[12]) if r[12] is not None else None,
        "draft_version": int(r[13]),
    }


class PurchaseOrderService:
    """Order lifecycle: create (standalone | RFQ award) → confirm (+number)
    → cancel (open only). Receipt is a contract-event seam (Phase 6)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _require_active_vendor_party(self, party_id: UUID, *, field: str) -> None:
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
            raise OrderError(f"referenced {field} not found in this tenant")

    async def create_order(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        vendor_party_id: UUID,
        company_id: UUID,
        currency: str,
        rfq_id: UUID | None = None,
        owner_user_id: UUID | None = None,
        lines: list[dict[str, Any]] | None = None,
        quoted_prices: list[Decimal] | None = None,
        request_key: UUID | None = None,
    ) -> UUID:
        """Create an open order, standalone or awarded from a sent RFQ.

        The award is transactional: the order row, its copied lines, the
        RFQ's award markers, and both audit records commit together — an
        award race loses its RFQ-status UPDATE and fails with
        :class:`RFQStateError` instead of double-awarding.
        """
        _require(policy, ORDER_MANAGE)
        if quoted_prices is not None and rfq_id is None:
            raise OrderError("Quoted prices require a source RFQ")
        if request_key is not None and rfq_id is not None:
            raise OrderError("A save key can only be used for standalone purchase orders.")
        currency = _check_currency(currency)
        checked_lines: list[dict[str, Any]] = []
        order_id = uuid4()
        if rfq_id is None:
            if lines is None:
                raise OrderError("standalone orders require lines")
            checked_lines = [_check_order_line(line) for line in lines]
            if request_key is not None:
                order_id = await lock_create_id(
                    self._session, "order", tenant_id, actor_id, request_key
                )
                existing = await self.get_order(order_id)
                if existing is not None:
                    if existing["draft_version"] != 1:
                        raise OrderError(
                            "This order was saved and has since been edited. Check the order list."
                        )
                    if (
                        existing["vendor_party_id"] != str(vendor_party_id)
                        or existing["company_id"] != str(company_id)
                        or existing["owner_user_id"]
                        != (str(owner_user_id) if owner_user_id else None)
                        or existing["currency"] != currency
                        or existing["lines"] != saved_line_values(checked_lines)
                    ):
                        raise OrderError("This save request belongs to a different order.")
                    return order_id
        await self._require_active_vendor_party(vendor_party_id, field="vendor party")
        # Acting fiscal company must belong to THIS tenant (controlled 409;
        # the composite FK + tenancy CHECK in migration 0009 are the
        # structural backstop — this pre-check keeps the error a domain one).
        company_exists = (
            await self._session.execute(
                text("SELECT 1 FROM companies WHERE id = :cid"),
                {"cid": str(company_id)},
            )
        ).first()
        if company_exists is None:
            raise OrderError("referenced company not found in this tenant")

        rfq_status: str | None = None
        rfq_currency: str | None = None
        rfq_party: UUID | None = None
        if rfq_id is not None:
            rfq_row = (
                await self._session.execute(
                    text(
                        "SELECT status, vendor_party_id, currency"
                        " FROM purchase_rfqs WHERE id = :rid"
                    ),
                    {"rid": str(rfq_id)},
                )
            ).first()
            if rfq_row is None:
                raise OrderNotFoundError("RFQ not found")
            rfq_status, rfq_party_raw, rfq_currency_raw = rfq_row
            # M1 (post-QA): the awarding order MUST be issued to the RFQ's own
            # authoritative vendor. The RFQ row — not the client body — is the
            # identity authority for the award; a mismatch is a controlled
            # domain conflict BEFORE any write (no PO row, no award markers,
            # no number allocation, no audit, no outbox entry).
            rfq_party = UUID(str(rfq_party_raw))
            if rfq_party != vendor_party_id:
                raise OrderError(
                    "order vendor does not match the RFQ vendor;"
                    " an RFQ can only be awarded to its own vendor"
                )
            rfq_currency = str(rfq_currency_raw)
            if rfq_status not in ("draft", "sent"):
                raise OrderError(f"RFQ is already {rfq_status}; only unsent or sent RFQs award")
            if rfq_currency != currency:
                raise OrderError("order currency must match the RFQ currency")
            rfq_lines = (
                await self._session.execute(
                    text(
                        "SELECT product_code, unit_of_measure, quantity, target_price"
                        " FROM purchase_rfq_lines WHERE rfq_id = :rid"
                        " ORDER BY position ASC"
                    ),
                    {"rid": str(rfq_id)},
                )
            ).all()
            if quoted_prices is not None and len(quoted_prices) != len(rfq_lines):
                raise OrderError("Enter a quoted price for each RFQ item")
            for index, r in enumerate(rfq_lines):
                price = quoted_prices[index] if quoted_prices is not None else r[3]
                if price is None:
                    raise OrderError(
                        f"RFQ line {r[0]!r} has no target price; set one before awarding"
                    )
                checked_lines.append(
                    _check_order_line(
                        {
                            "product_code": str(r[0]),
                            "unit_of_measure": str(r[1]),
                            "quantity": Decimal(str(r[2])),
                            "unit_price": price,
                        }
                    )
                )
            if not checked_lines:
                raise OrderError("RFQ has no lines to award")
        try:
            await self._session.execute(
                text(
                    "INSERT INTO purchase_orders (id, tenant_id, vendor_party_id, rfq_id,"
                    " rfq_vendor_party_id, company_id, owner_user_id, currency, status)"
                    " VALUES (:id, :tid, :pid, :rid, :rpid, :cid, :oid, :ccy, 'open')"
                ),
                {
                    "id": str(order_id),
                    "tid": str(tenant_id),
                    "pid": str(vendor_party_id),
                    "rid": str(rfq_id) if rfq_id else None,
                    # M1 provenance: the RFQ's own vendor rides on the award and
                    # is DB-enforced (via composite FK to the RFQ) to match.
                    "rpid": str(rfq_party) if rfq_party is not None else None,
                    "cid": str(company_id),
                    "oid": str(owner_user_id) if owner_user_id else None,
                    "ccy": currency,
                },
            )
        except Exception as exc:
            if rfq_id is not None and is_unique_violation(exc):
                # M3 backstop lost an interleaving race: a concurrent
                # transaction committed its award INSERT between this
                # transaction's RFQ pre-checks and this INSERT (the status
                # guard below runs AFTER the order row exists). Translate the
                # raw constraint error to the SAME controlled domain conflict
                # the award guard produces — never an uncontrolled 500.
                raise RFQStateError("RFQ is already awarded") from exc
            raise
        await self._insert_lines(order_id, tenant_id, checked_lines)
        if rfq_id is not None:
            await self._mark_awarded(
                tenant_id=tenant_id,
                actor=actor,
                rfq_id=rfq_id,
                order_id=order_id,
            )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.order_created",
            resource_type="purchase_order",
            resource_id=str(order_id),
            context={
                "vendor_party_id": str(vendor_party_id),
                "from_rfq": str(rfq_id) if rfq_id else None,
                "line_count": str(len(checked_lines)),
            },
        )
        await emit_purchase_event(
            self._session,
            name="purchase.order.created",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "order_id": str(order_id),
                "vendor_party_id": str(vendor_party_id),
                "from_rfq": str(rfq_id) if rfq_id else None,
            },
        )
        return order_id

    async def _mark_awarded(
        self, *, tenant_id: UUID, actor: Any, rfq_id: UUID, order_id: UUID
    ) -> None:
        """Record the ONE-WAY award of an RFQ to a purchase order.

        Called inside the SAME transaction that inserts the order (atomic
        provenance, ADR-0005 coherence). The conditional UPDATE is the
        concurrency guard: two concurrent awards of one RFQ cannot both win
        — the loser sees the RFQ already awarded and fails with
        :class:`RFQStateError`.
        """
        result = await self._session.execute(
            text(
                "UPDATE purchase_rfqs SET status = 'awarded',"
                " awarded_order_id = :oid, awarded_at = NOW()"
                " WHERE id = :rid AND status IN ('draft', 'sent')"
            ),
            {"rid": str(rfq_id), "oid": str(order_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status, awarded_order_id FROM purchase_rfqs WHERE id = :rid"),
                    {"rid": str(rfq_id)},
                )
            ).first()
            if existing is None:
                raise RFQError("RFQ not found")
            raise RFQStateError(
                f"RFQ is already {existing[0]}"
                + (f" (order {existing[1]})" if existing[1] is not None else "")
            )
        await emit_purchase_event(
            self._session,
            name="purchase.rfq.awarded",
            tenant_id=tenant_id,
            actor=actor,
            payload={"rfq_id": str(rfq_id), "order_id": str(order_id)},
        )

    async def _has_active_approval(self, order_id: UUID, version: int) -> bool:
        return bool(
            await self._session.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM approvals WHERE subject_type='purchase.order'"
                    " AND subject_id=:id AND permission=:permission"
                    " AND status IN ('pending','approved')"
                    " AND COALESCE(payload->>'draft_version', '1')=:version)"
                ),
                {"id": str(order_id), "permission": ORDER_MANAGE, "version": str(version)},
            )
        )

    async def edit_draft(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Actor,
        actor_id: str,
        order_id: UUID,
        expected_version: int,
        lines: list[dict[str, Any]],
    ) -> None:
        _require(policy, ORDER_READ)
        _require(policy, ORDER_MANAGE)
        if not 1 <= len(lines) <= 200:
            raise OrderError("A draft needs between one and 200 items.")
        checked = [_check_order_line(line) for line in lines]
        row = (
            await self._session.execute(
                text(
                    "SELECT status, draft_version, company_id FROM purchase_orders"
                    " WHERE id=:id FOR UPDATE"
                ),
                {"id": order_id},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("Purchase order not found.")
        status, version, company_id = row
        if status != "open":
            raise OrderStateError("Only a draft purchase order can be edited.")
        if version != expected_version:
            raise OrderStateError("This draft changed. Reload the order before saving again.")
        if await self._has_active_approval(order_id, version):
            raise OrderStateError("This draft is locked for approval. Reload to check its status.")
        await self._session.execute(
            text("DELETE FROM purchase_order_lines WHERE order_id=:id"), {"id": order_id}
        )
        await self._insert_lines(order_id, tenant_id, checked)
        await self._session.execute(
            text("UPDATE purchase_orders SET draft_version=draft_version+1 WHERE id=:id"),
            {"id": order_id},
        )
        context = {
            "order_id": str(order_id),
            "draft_version": version + 1,
            "line_count": len(checked),
        }
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.order_edited",
            resource_type="purchase_order",
            resource_id=str(order_id),
            context=context,
        )
        await emit_purchase_event(
            self._session,
            name="purchase.order.edited",
            tenant_id=tenant_id,
            actor=actor,
            company_id=company_id,
            payload=context,
        )

    async def confirm_order(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        order_id: UUID,
        company_id: UUID | None = None,
        approval_request_id: UUID | None = None,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        """Confirm an open order: allocate the PO number, set confirmed_at.

        Approval hook: when the order total exceeds
        ``APPROVAL_THRESHOLD_MINOR``, an APPROVED approval request naming
        ``corebase.purchase.order.manage`` with the order id must be
        supplied or resolved from an existing approved request — the Phase 1
        primitive (SoD + policy) is the gate;
        Purchase never decides its own request (requester cannot confirm
        solo above the threshold).
        """
        _require(policy, ORDER_MANAGE)
        row = (
            await self._session.execute(
                text(
                    "SELECT status, vendor_party_id, company_id, draft_version"
                    " FROM purchase_orders WHERE id=:oid FOR UPDATE"
                ),
                {"oid": str(order_id)},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("order not found")
        stored_company = UUID(str(row[2]))
        if company_id is not None and company_id != stored_company:
            raise OrderError("The order belongs to a different company.")
        company_id = stored_company
        if row[0] != "open":
            raise OrderStateError(
                f"Order is already {row[0]}. Reload it to see its current status."
            )
        version = int(row[3])
        if expected_version is not None and expected_version != version:
            raise OrderStateError("This draft changed. Reload the order and review its items.")
        await self._require_active_vendor_party(UUID(str(row[1])), field="vendor party")
        lines = await self._lines(order_id)
        if not lines:
            raise OrderError("An order needs at least one item before confirmation.")
        # GOVERNANCE value: the EXACT authoritative total (M-P4-1). The
        # display integer is computed too (returned for API response only)
        # but NEVER gates the approval decision.
        exact_total = po_total_exact(lines)
        display_total = po_total_minor(lines)
        if exact_total > APPROVAL_THRESHOLD:
            if approval_request_id is None:
                approval_request_id = await self._approved_request(order_id, tenant_id, version)
            if approval_request_id is None:
                raise OrderError("Approval is required before this order can be confirmed.")
            await self._require_approval(
                tenant_id=tenant_id,
                order_id=order_id,
                approval_request_id=approval_request_id,
                audit=audit,
                actor_id=actor_id,
                draft_version=version,
            )
        elif approval_request_id is not None:
            raise OrderError("approval_request_id supplied but order does not require approval")
        try:
            await NumberingService(self._session).ensure_series(
                tenant_id=tenant_id, company_id=company_id, doc_type=_DOC_TYPE, prefix="PO"
            )
            series_id, number = await NumberingService(self._session).allocate(
                tenant_id=tenant_id,
                company_id=company_id,
                doc_type=_DOC_TYPE,
            )
        except NumberSeriesError as exc:
            # Explicitly inactive/invalid configuration stays a controlled
            # conflict; ensure_series never re-enables an existing series.
            raise OrderError(str(exc)) from exc
        result = await self._session.execute(
            text(
                "UPDATE purchase_orders SET status = 'confirmed', confirmed_at = NOW(),"
                " po_number = :num WHERE id = :oid AND status = 'open'"
            ),
            {"num": number, "oid": str(order_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status FROM purchase_orders WHERE id = :oid"),
                    {"oid": str(order_id)},
                )
            ).first()
            if existing is None:
                raise OrderNotFoundError("order not found")
            raise OrderStateError(f"order is already {existing[0]}")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.order_confirmed",
            resource_type="purchase_order",
            resource_id=str(order_id),
            context={
                "po_number": number,
                "series_id": str(series_id),
                "company_id": str(company_id),
            },
        )
        await emit_purchase_event(
            self._session,
            name="purchase.order.confirmed",
            tenant_id=tenant_id,
            actor=actor,
            payload={"order_id": str(order_id), "po_number": number, "company_id": str(company_id)},
            company_id=company_id,
        )
        return {"po_number": number, "total_minor": display_total}

    async def _approved_request(self, order_id: UUID, tenant_id: UUID, version: int) -> UUID | None:
        row = (
            await self._session.execute(
                text(
                    "SELECT id FROM approvals WHERE tenant_id=:tid "
                    "AND subject_type='purchase.order' "
                    "AND subject_id=:oid AND permission=:permission AND status='approved' "
                    "AND COALESCE(payload->>'draft_version', '1') = :version "
                    "ORDER BY created_at DESC,id DESC LIMIT 1"
                ),
                {
                    "tid": str(tenant_id),
                    "oid": str(order_id),
                    "permission": ORDER_MANAGE,
                    "version": str(version),
                },
            )
        ).first()
        return UUID(str(row[0])) if row else None

    async def confirmation_status(
        self, *, order_id: UUID, policy: PolicyService
    ) -> dict[str, bool | int]:
        policy.require(ORDER_READ)
        policy.require(ORDER_MANAGE)
        order = await self.get_order(order_id)
        if order is None:
            raise OrderNotFoundError("order not found")
        if order["status"] != "open":
            raise OrderStateError(f"Order is already {order['status']}. Reload the order.")
        vendor = (
            await self._session.execute(
                text(
                    "SELECT 1 FROM purchase_vendors v JOIN parties p "
                    "ON p.id=v.party_id AND p.tenant_id=v.tenant_id WHERE v.party_id=:pid "
                    "AND v.deactivated_at IS NULL AND p.deactivated_at IS NULL"
                ),
                {"pid": order["vendor_party_id"]},
            )
        ).first()
        series = (
            await self._session.execute(
                text("SELECT active FROM number_series WHERE company_id=:cid AND doc_type=:doc"),
                {"cid": order["company_id"], "doc": _DOC_TYPE},
            )
        ).first()
        required = po_total_exact(order["lines"]) > APPROVAL_THRESHOLD
        version = int(order["draft_version"])
        return {
            "draft_version": version,
            "edit_available": not await self._has_active_approval(order_id, version),
            "has_items": bool(order["lines"]),
            "vendor_available": vendor is not None,
            "numbering_available": series is None or bool(series[0]),
            "approval_required": required,
            "approval_available": required
            and await self._approved_request(order_id, policy.tenant_id, version) is not None,
        }

    async def _require_approval(
        self,
        *,
        tenant_id: UUID,
        order_id: UUID,
        approval_request_id: UUID,
        audit: AuditService,
        actor_id: str,
        draft_version: int,
    ) -> None:
        """Verify an APPROVED approval for THIS order (Phase 1 primitive row).

        The primitive itself enforced SoD and the policy check at decision
        time (its own choke point); Purchase reads the DECISION — tenant-
        scoped (RLS applies), subject-bound to THIS order, naming the
        Purchase manage permission. A pending/rejected/mismatched request
        never licenses confirmation. Raw-SQL read of the Core-owned
        ``approvals`` table is the established cross-tier read pattern (RLS
        is the access boundary).
        """
        row = (
            await self._session.execute(
                text(
                    "SELECT status, subject_type, subject_id, permission,"
                    " COALESCE(payload->>'draft_version', '1')"
                    " FROM approvals WHERE id = :aid AND tenant_id = :tid"
                ),
                {"aid": str(approval_request_id), "tid": str(tenant_id)},
            )
        ).first()
        if row is None:
            raise OrderError("approval request not found in this tenant")
        status, subject_type, subject_id, permission, version = row
        if (
            str(status) != "approved"
            or str(subject_type) != "purchase.order"
            or str(subject_id) != str(order_id)
            or str(permission) != ORDER_MANAGE
            or version != str(draft_version)
        ):
            raise OrderError("order requires an approved approval request for this order")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.order_approval_checked",
            resource_type="purchase_order",
            resource_id=str(order_id),
            context={"approval_request_id": str(approval_request_id)},
        )

    async def cancel_order(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        order_id: UUID,
    ) -> None:
        """Cancel an OPEN order (one-way; confirmed orders are never
        cancelled by this primitive — reversal semantics belong to later
        phases)."""
        _require(policy, ORDER_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE purchase_orders SET status = 'cancelled', cancelled_at = NOW()"
                " WHERE id = :oid AND status = 'open'"
            ),
            {"oid": str(order_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status FROM purchase_orders WHERE id = :oid"),
                    {"oid": str(order_id)},
                )
            ).first()
            if existing is None:
                raise OrderNotFoundError("order not found")
            raise OrderStateError(f"order is {existing[0]}; only open orders cancel")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.order_cancelled",
            resource_type="purchase_order",
            resource_id=str(order_id),
        )
        await emit_purchase_event(
            self._session,
            name="purchase.order.cancelled",
            tenant_id=tenant_id,
            actor=actor,
            payload={"order_id": str(order_id)},
        )

    async def receive_order(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Actor,
        actor_id: str,
        order_id: UUID,
        note: str | None = None,
    ) -> dict[str, str | None]:
        """Record one full delivery against the confirmed order."""
        _require(policy, ORDER_MANAGE)
        note = (note or "").strip() or None
        if note is not None and len(note) > 500:
            raise OrderError("Receipt note must be at most 500 characters.")
        row = (
            await self._session.execute(
                text(
                    "SELECT status, company_id, vendor_party_id, po_number,"
                    " received_at, receipt_note"
                    " FROM purchase_orders WHERE id = :id FOR UPDATE"
                ),
                {"id": order_id},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("Purchase order not found.")
        status, company_id, vendor_party_id, number, received_at, previous_note = row
        if status != "confirmed":
            raise OrderStateError("Confirm the purchase order before recording receipt.")
        if received_at is not None:
            if note != previous_note:
                raise OrderStateError("Receipt is already recorded. Reload the order to see it.")
            return {"received_at": str(received_at), "receipt_note": previous_note}

        saved_at = (
            await self._session.execute(
                text(
                    "UPDATE purchase_orders SET received_at = clock_timestamp(),"
                    " receipt_note = :note"
                    " WHERE id = :id RETURNING received_at"
                ),
                {"id": order_id, "note": note},
            )
        ).scalar_one()
        context = {
            "order_id": str(order_id),
            "po_number": str(number),
            "company_id": str(company_id),
            "vendor_party_id": str(vendor_party_id),
            "received_at": saved_at.isoformat(),
        }
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.order_received",
            resource_type="purchase_order",
            resource_id=str(order_id),
            context=context,
        )
        await emit_purchase_event(
            self._session,
            name="purchase.order.received",
            tenant_id=tenant_id,
            actor=actor,
            company_id=company_id,
            payload=context,
        )
        return {"received_at": str(saved_at), "receipt_note": note}

    async def _order_vendor_party(self, order_id: UUID) -> UUID:
        row = (
            await self._session.execute(
                text("SELECT vendor_party_id FROM purchase_orders WHERE id = :oid"),
                {"oid": str(order_id)},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("order not found")
        return UUID(str(row[0]))

    async def _insert_lines(
        self, order_id: UUID, tenant_id: UUID, checked_lines: list[dict[str, Any]]
    ) -> None:
        for position, line in enumerate(checked_lines, start=1):
            await self._session.execute(
                text(
                    "INSERT INTO purchase_order_lines"
                    " (id, tenant_id, order_id, product_code, unit_of_measure,"
                    " quantity, unit_price, position)"
                    " VALUES (:id, :tid, :oid2, :pc, :uom, :qty, :price, :position)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "oid2": str(order_id),
                    "position": position,
                    "pc": line["product_code"],
                    "uom": line["unit_of_measure"],
                    "qty": line["quantity"],
                    "price": line["unit_price"],
                },
            )

    async def _lines(self, order_id: UUID) -> list[dict[str, Any]]:
        """Order lines with exact decimal STRINGS (API/out rendering contract;
        internal math re-parses via ``Decimal(str(...))`` — exact either way)."""
        rows = (
            await self._session.execute(
                text(
                    "SELECT product_code, unit_of_measure, quantity, unit_price"
                    " FROM purchase_order_lines WHERE order_id = :oid"
                    " ORDER BY position ASC"
                ),
                {"oid": str(order_id)},
            )
        ).all()
        return [
            {
                "product_code": str(r[0]),
                "unit_of_measure": str(r[1]),
                "quantity": str(r[2]),
                "unit_price": str(r[3]),
            }
            for r in rows
        ]

    async def get_order(self, order_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(f"{_ORDER_COLUMNS} WHERE id = :oid FOR SHARE"), {"oid": str(order_id)}
            )
        ).first()
        if row is None:
            return None
        result = _row_to_dict(row)
        result["lines"] = await self._lines(order_id)
        return result

    async def list_orders(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        q: str = "",
        status: str | None = None,
        receipt_status: str | None = None,
        vendor_party_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if vendor_party_id is not None:
            clauses.append("vendor_party_id = :vendor_party_id")
            params["vendor_party_id"] = vendor_party_id
        if status is not None:
            clauses.append("status = :status")
            params["status"] = status
        if receipt_status == "received":
            clauses.append("received_at IS NOT NULL")
        elif receipt_status == "awaiting":
            clauses.append("status = 'confirmed' AND received_at IS NULL")
        if q.strip():
            clauses.append(
                "(strpos(lower(id::text), lower(:q)) > 0 "
                "OR strpos(lower(coalesce(po_number, '')), lower(:q)) > 0 OR EXISTS "
                "(SELECT 1 FROM purchase_order_lines l WHERE l.order_id=purchase_orders.id "
                "AND strpos(lower(l.product_code), lower(:q)) > 0))"
            )
            params["q"] = q.strip()
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        rows = (
            await self._session.execute(
                text(
                    f"{_ORDER_COLUMNS}{where} ORDER BY created_at ASC, id ASC "
                    "LIMIT :limit OFFSET :offset"
                ),
                params,
            )
        ).all()
        return [_row_to_dict(r) for r in rows]


def _check_order_line(line: dict[str, Any]) -> dict[str, Any]:
    """Validate one STANDALONE order line (exact decimals; INV-09).

    Same invariants as the RFQ line check but with a REQUIRED unit_price
    (an order is always priced; only RFQ target prices are optional).
    """
    product_code = line.get("product_code")
    if not isinstance(product_code, str):
        raise OrderError("line product_code must be a string")
    product_code = _check_text(product_code, field="product_code", max_length=100)
    uom = line.get("unit_of_measure")
    if not isinstance(uom, str):
        raise OrderError("line unit_of_measure must be a string")
    uom = _check_text(uom, field="unit_of_measure", max_length=50)
    from .pricing import validate_purchase_input
    from .rfqs import _parse_exact

    quantity = _parse_exact(line.get("quantity"), field="quantity")
    unit_price = _parse_exact(line.get("unit_price"), field="unit_price")
    checked_price, checked_qty = validate_purchase_input(unit_price, quantity)
    return {
        "product_code": product_code,
        "unit_of_measure": uom,
        "quantity": checked_qty,
        "unit_price": checked_price,
    }


__all__ = [
    "APPROVAL_THRESHOLD",
    "APPROVAL_THRESHOLD_MINOR",
    "ORDER_MANAGE",
    "ORDER_READ",
    "OrderApprovalRequiredError",
    "OrderError",
    "OrderNotFoundError",
    "OrderStateError",
    "PurchaseOrderService",
    "po_total_exact",
    "po_total_minor",
]
