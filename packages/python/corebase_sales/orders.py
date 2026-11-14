"""Sales order service — §30 Sales row ("orders; approval hooks; delivery
handoff (contract) to inventory").

An order is confirmed per acting fiscal company and numbered from the
Foundation NumberSeries (``doc_type="SO"``) — the allocation commits
atomically with the confirm act, so a rollback can never burn a number
semantically (an allocated-then-rolled-back number leaves the ordinary,
documented gap). Confirmation of an order exceeding the approval threshold
demands the Phase 1 approvals primitive FIRST: the primitive enforces
requester ≠ decider (SoD) and the ``corebase.sales.order.manage`` policy
check through its own choke point; Sales treats the approved request as the
confirm license and audits the linkage on both sides.

Delivery handoff is a CONTRACT EVENT: ``sales.order.inventory-handoff``
declared in the manifest, emitted inside the delivery transaction. No stock
rows are touched — inventory is Phase 5 (§30); the event vocabulary is the
contract surface the §30 exit criterion exercises.
"""

from decimal import Decimal, localcontext
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_business_foundation import NumberingService, NumberSeriesError
from corebase_core import AuditService, PolicyService

from .events import emit_sales_event
from .models import MONEY_SCALE

ORDER_READ = "corebase.sales.order.read"
ORDER_MANAGE = "corebase.sales.order.manage"

# A version alone is guessable through the generic Core approvals endpoint.
# The token is generated only when the edited revision exists.
APPROVAL_DRAFT_MATCH = (
    "COALESCE(payload->>'draft_version', '1')=:version"
    " AND payload->>'draft_token' IS NOT DISTINCT FROM"
    " (SELECT draft_token::text FROM sales_orders WHERE id=CAST(:oid AS uuid))"
)

_DOC_TYPE = "SO"
_MAX_TEXT = 300
_CURRENCY_LENGTH = 3

#: Orders with a total above this many minor units require an approval
#: request decision before confirmation (§30 "approval hooks"). A module
#: constant — tenant pricing thresholds are Studio/tenant-configuration
#: territory later; the HOOK mechanism is what Phase 4 delivers.
#: Minor unit = 10^-6 currency (the Money persistence scale), an exact
#: domain convention — NOT a "2 decimal places" currency assumption.
APPROVAL_THRESHOLD_MINOR = 1_000_000_000_000  # 1,000,000.000000
#: Exact Decimal view of the SAME threshold — the single source of truth for
#: the governance comparison is derived so the two can never drift (M-P4-1:
#: the approval gate compares EXACT totals, never truncated integers).
APPROVAL_THRESHOLD = Decimal(APPROVAL_THRESHOLD_MINOR).scaleb(-MONEY_SCALE)

#: Precision for the exact authoritative total (L-P4-1): derived from Sales
#: domain bounds — 40 significant digits for one line product (two 20-digit
#: operands), 43 for the API-bounded 200-line sum, generous headroom for
#: direct service callers. See ``order_total_exact``.
_EXACT_TOTAL_PRECISION = 64


class OrderError(ValueError):
    """An order request violates the Sales order contract."""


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


def _check_currency(currency: str) -> str:
    if len(currency) != _CURRENCY_LENGTH or not currency.isascii() or not currency.isalpha():
        raise OrderError("currency must be an ISO 4217 alpha-3 code")
    return currency.upper()


def _line_total_minor(quantity: Decimal, unit_price: Decimal) -> int:
    """DISPLAY total of one line in exact minor units (ROUND_DOWN of the
    exact scale-12 product; M-P4-1 note: per-line truncation DROPS real
    currency dust, so this helper is DISPLAY-ONLY and must never gate
    authorization/governance — see ``order_total_exact``).

    Both operands are already scale-6 Decimals (validated); the product is
    computed on integer minor units exactly, then truncated — the truncation
    is exact because scale(6) x scale(6) leaves scale 12, and the fractional
    part beyond 6 digits is REAL money remainder, deliberately dropped here
    (documented display-total semantics; authoritative amounts stay on the
    lines themselves).
    """
    scaled = (quantity * unit_price).scaleb(MONEY_SCALE)
    return int(scaled.to_integral_value(rounding="ROUND_DOWN"))


def order_total_minor(lines: list[dict[str, Any]]) -> int:
    """DISPLAY total across lines in integer minor units (ROUND_DOWN).

    Display/integration representation ONLY (§5 separation): NOT safe for
    governance — use :func:`order_total_exact` for approval/threshold logic.
    """
    return sum(
        _line_total_minor(Decimal(str(line["quantity"])), Decimal(str(line["unit_price"])))
        for line in lines
    )


def order_total_exact(lines: list[dict[str, Any]]) -> Decimal:
    """AUTHORITATIVE exact order total in currency units (M-P4-1 fix).

    Sum of exact scale-12 line products (quantity x unit_price, both
    validated scale-6 Decimals) — NO truncation, rounding, or context
    sensitivity. This is the value the approval-governance comparison MUST
    use (§4 safety property: ``exact_total > threshold`` can never be
    evaluated as "not above threshold" by any representation loss). Display
    totals remain a separate concern (:func:`order_total_minor`).

    L-P4-1 hardening: the multiplication and accumulation run in a LOCAL
    context with precision mathematically derived from the Sales domain, so
    a hostile AMBIENT Decimal context can never round the authoritative
    total (the CRM M-NEW precedent, applied to Sales bounds):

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


class SalesOrderService:
    """Order lifecycle: create → confirm (+number) → deliver → handoff."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def convert_quote(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        quote_id: UUID,
        company_id: UUID,
        expected_version: int,
    ) -> tuple[UUID, bool]:
        """Convert the reviewed version, deriving all sale data from the quote.

        The existing one-to-one conversion markers also make an identical
        retry return its original order; no additional request-key table is
        needed. Different company/version intents remain conflicts.
        """
        from .quotes import QUOTE_READ

        _require(policy, ORDER_MANAGE)
        _require(policy, ORDER_READ)
        _require(policy, QUOTE_READ)
        row = (
            await self._session.execute(
                text(
                    "SELECT status, version, party_id, currency, converted_order_id, owner_user_id "
                    "FROM sales_quotes WHERE id = :qid FOR UPDATE"
                ),
                {"qid": str(quote_id)},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("quotation not found")
        quote_status, version, party_id, currency, converted_id, owner_id = row
        if quote_status == "converted":
            existing = await self.get_order(UUID(str(converted_id)))
            if (
                existing is not None
                and expected_version == version - 1
                and existing["company_id"] == str(company_id)
            ):
                return UUID(existing["id"]), False
            raise OrderStateError(
                "This quotation already has an order. Reload it to view the order."
            )
        if quote_status != "open" or expected_version != version:
            raise OrderStateError("This quotation has changed. Reload it before creating an order.")
        order_id = await self.create_order(
            tenant_id=tenant_id,
            policy=policy,
            audit=audit,
            actor=actor,
            actor_id=actor_id,
            customer_party_id=UUID(str(party_id)),
            company_id=company_id,
            currency=str(currency),
            quote_id=quote_id,
            owner_user_id=UUID(str(owner_id)) if owner_id is not None else None,
        )
        return order_id, True

    async def _require_active_party(self, party_id: UUID, *, field: str) -> None:
        active = (
            await self._session.execute(
                text("SELECT 1 FROM parties WHERE id = :pid AND deactivated_at IS NULL"),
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
        customer_party_id: UUID,
        company_id: UUID,
        currency: str,
        quote_id: UUID | None = None,
        owner_user_id: UUID | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> UUID:
        """Create an open order, standalone or converted from an open quote.

        Conversion is transactional: the order row, its copied lines, the
        quote's conversion markers, audit and events commit together.
        Conversion locks the quote before copying lines; a competing caller
        sees the converted state instead of creating a second order.
        """
        _require(policy, ORDER_MANAGE)
        currency = _check_currency(currency)
        await self._require_active_party(customer_party_id, field="customer party")
        # Acting fiscal company must belong to THIS tenant (controlled 409;
        # the composite FK + tenancy CHECK in migration 0008 are the
        # structural backstop — this pre-check keeps the error a domain one).
        company_exists = (
            await self._session.execute(
                text("SELECT 1 FROM companies WHERE id = :cid"),
                {"cid": str(company_id)},
            )
        ).first()
        if company_exists is None:
            raise OrderError("referenced company not found in this tenant")
        from .quotes import SalesQuoteService

        checked_lines: list[dict[str, Any]] = []
        quote_status: str | None = None
        quote_currency: str | None = None
        if quote_id is not None:
            quote_row = (
                await self._session.execute(
                    text(
                        "SELECT status, party_id, currency FROM sales_quotes"
                        " WHERE id = :qid FOR UPDATE"
                    ),
                    {"qid": str(quote_id)},
                )
            ).first()
            if quote_row is None:
                raise OrderNotFoundError("quote not found")
            quote_status, quote_party_raw, quote_currency_raw = quote_row
            del quote_party_raw  # presence is enough: party provenance is the
            # customer_party_id anchor (composite FK); the quote's own row
            # keeps the original offer party for audit.
            quote_currency = str(quote_currency_raw)
            if quote_status != "open":
                raise OrderError(f"quote is already {quote_status}; only open quotes convert")
            if quote_currency != currency:
                raise OrderError("order currency must match the quote currency")
            quote_lines = (
                await self._session.execute(
                    text(
                        "SELECT product_code, unit_of_measure, quantity, unit_price"
                        " FROM sales_quote_lines WHERE quote_id = :qid"
                        " ORDER BY position ASC"
                    ),
                    {"qid": str(quote_id)},
                )
            ).all()
            checked_lines = [
                {
                    "product_code": str(r[0]),
                    "unit_of_measure": str(r[1]),
                    "quantity": Decimal(str(r[2])),
                    "unit_price": Decimal(str(r[3])),
                }
                for r in quote_lines
            ]
            if not checked_lines:
                raise OrderError("quote has no lines to convert")
        else:
            if lines is None:
                raise OrderError("standalone orders require lines")
            quote_service = SalesQuoteService(self._session)
            checked_lines = [quote_service._check_line(line) for line in lines]
        order_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO sales_orders (id, tenant_id, customer_party_id, quote_id,"
                " company_id, owner_user_id, currency, status)"
                " VALUES (:id, :tid, :pid, :qid, :cid, :oid, :ccy, 'open')"
            ),
            {
                "id": str(order_id),
                "tid": str(tenant_id),
                "pid": str(customer_party_id),
                "qid": str(quote_id) if quote_id else None,
                "cid": str(company_id),
                "oid": str(owner_user_id) if owner_user_id else None,
                "ccy": currency,
            },
        )
        await self._insert_lines(order_id, tenant_id, checked_lines)
        if quote_id is not None:
            await SalesQuoteService(self._session).mark_converted(
                tenant_id=tenant_id,
                actor=actor,
                quote_id=quote_id,
                order_id=order_id,
            )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.sales.order_created",
            resource_type="sales_order",
            resource_id=str(order_id),
            context={
                "customer_party_id": str(customer_party_id),
                "from_quote": str(quote_id) if quote_id else None,
                "line_count": str(len(checked_lines)),
            },
        )
        await emit_sales_event(
            self._session,
            name="sales.order.created",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "order_id": str(order_id),
                "customer_party_id": str(customer_party_id),
                "from_quote": str(quote_id) if quote_id else None,
            },
        )
        return order_id

    async def _insert_lines(
        self, order_id: UUID, tenant_id: UUID, lines: list[dict[str, Any]]
    ) -> None:
        for position, line in enumerate(lines, start=1):
            await self._session.execute(
                text(
                    "INSERT INTO sales_order_lines"
                    " (id, tenant_id, order_id, product_code, unit_of_measure,"
                    " quantity, unit_price, position)"
                    " VALUES (:id, :tid, :oid, :pc, :uom, :qty, :price, :position)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "oid": str(order_id),
                    "position": position,
                    "pc": line["product_code"],
                    "uom": line["unit_of_measure"],
                    "qty": line["quantity"],
                    "price": line["unit_price"],
                },
            )

    async def _has_active_approval(self, order_id: UUID, version: int) -> bool:
        return bool(
            await self._session.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM approvals WHERE subject_type='sales.order'"
                    " AND subject_id=:oid AND permission=:permission"
                    " AND status IN ('pending','approved')"
                    f" AND {APPROVAL_DRAFT_MATCH})"
                ),
                {"oid": str(order_id), "permission": ORDER_MANAGE, "version": str(version)},
            )
        )

    async def edit_draft(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        order_id: UUID,
        expected_version: int,
        lines: list[dict[str, Any]],
    ) -> None:
        _require(policy, ORDER_READ)
        _require(policy, ORDER_MANAGE)
        if not 1 <= len(lines) <= 200:
            raise OrderError("A draft needs between one and 200 items.")
        from .quotes import SalesQuoteService

        quote_service = SalesQuoteService(self._session)
        checked = [quote_service._check_line(line) for line in lines]
        row = (
            await self._session.execute(
                text(
                    "SELECT status, draft_version, company_id FROM sales_orders"
                    " WHERE id=:oid FOR UPDATE"
                ),
                {"oid": str(order_id)},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("order not found")
        status, version, company_id = row
        if status != "open":
            raise OrderStateError("Only a draft sales order can be edited.")
        if version != expected_version:
            raise OrderStateError("This draft changed. Reload the order before saving again.")
        if await self._has_active_approval(order_id, version):
            raise OrderStateError("This draft is locked for approval. Reload to check its status.")
        await self._session.execute(
            text("DELETE FROM sales_order_lines WHERE order_id=:oid"), {"oid": str(order_id)}
        )
        await self._insert_lines(order_id, tenant_id, checked)
        await self._session.execute(
            text(
                "UPDATE sales_orders SET draft_version=draft_version+1, draft_token=:token"
                " WHERE id=:oid"
            ),
            {"oid": str(order_id), "token": uuid4()},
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
            action="corebase.sales.order_edited",
            resource_type="sales_order",
            resource_id=str(order_id),
            context=context,
        )
        await emit_sales_event(
            self._session,
            name="sales.order.edited",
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
        expected_version: int = 1,
    ) -> dict[str, Any]:
        """Confirm an open order: allocate the SO number, set confirmed_at.

        Approval hook: when the order total exceeds
        ``APPROVAL_THRESHOLD_MINOR``, an APPROVED approval request naming
        ``corebase.sales.order.manage`` with the order id must exist. An
        explicit request id is checked; otherwise the server resolves an
        already-approved request. The Phase 1 primitive (SoD + policy) is the gate; Sales never
        decides its own request (requester cannot confirm solo above the
        threshold).
        """
        _require(policy, ORDER_MANAGE)
        row = (
            await self._session.execute(
                text(
                    "SELECT status, customer_party_id, company_id, draft_version FROM sales_orders "
                    "WHERE id = :oid FOR UPDATE"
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
        if version != expected_version:
            raise OrderStateError("This draft changed. Reload the order and review its items.")
        await self._require_active_party(UUID(str(row[1])), field="customer party")
        lines = await self._lines(order_id)
        if not lines:
            raise OrderError("An order needs at least one item before confirmation.")
        # GOVERNANCE value: the EXACT authoritative total (M-P4-1). The
        # display integer is computed too (returned for API response only)
        # but NEVER gates the approval decision.
        exact_total = order_total_exact(lines)
        display_total = order_total_minor(lines)
        if exact_total > APPROVAL_THRESHOLD:
            if approval_request_id is None:
                approval_request_id = await self._approved_request(order_id, tenant_id, version)
            if approval_request_id is None:
                raise OrderApprovalRequiredError(
                    "Approval is required before this order can be confirmed."
                )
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
            numbering = NumberingService(self._session)
            await numbering.ensure_series(
                tenant_id=tenant_id, company_id=company_id, doc_type=_DOC_TYPE, prefix="SO"
            )
            series_id, number = await numbering.allocate(
                tenant_id=tenant_id,
                company_id=company_id,
                doc_type=_DOC_TYPE,
            )
        except NumberSeriesError as exc:
            # First use creates the default series; an explicitly inactive
            # series stays inactive and produces a controlled conflict.
            raise OrderError(str(exc)) from exc
        result = await self._session.execute(
            text(
                "UPDATE sales_orders SET status = 'confirmed', confirmed_at = NOW(),"
                " order_number = :num WHERE id = :oid AND status = 'open'"
            ),
            {"num": number, "oid": str(order_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status FROM sales_orders WHERE id = :oid"),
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
            action="corebase.sales.order_confirmed",
            resource_type="sales_order",
            resource_id=str(order_id),
            context={
                "order_number": number,
                "series_id": str(series_id),
                "company_id": str(company_id),
            },
        )
        await emit_sales_event(
            self._session,
            name="sales.order.confirmed",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "order_id": str(order_id),
                "order_number": number,
                "company_id": str(company_id),
            },
            company_id=company_id,
        )
        return {"order_number": number, "total_minor": display_total}

    async def _approved_request(self, order_id: UUID, tenant_id: UUID, version: int) -> UUID | None:
        """Resolve only an already-approved request for this order and action."""
        row = (
            await self._session.execute(
                text(
                    "SELECT id FROM approvals WHERE subject_type = 'sales.order' "
                    "AND tenant_id = :tid AND subject_id = :oid "
                    "AND permission = :permission AND status = 'approved' "
                    f"AND {APPROVAL_DRAFT_MATCH} "
                    "ORDER BY created_at DESC, id DESC LIMIT 1"
                ),
                {
                    "oid": str(order_id),
                    "tid": str(tenant_id),
                    "permission": ORDER_MANAGE,
                    "version": str(version),
                },
            )
        ).first()
        return UUID(str(row[0])) if row is not None else None

    async def confirmation_status(
        self, *, order_id: UUID, policy: PolicyService
    ) -> dict[str, bool | int]:
        """Read-only prerequisites; confirmation revalidates all of them."""
        _require(policy, ORDER_MANAGE)
        _require(policy, ORDER_READ)
        row = (
            await self._session.execute(
                text(
                    "SELECT status, company_id, draft_version FROM sales_orders"
                    " WHERE id=:oid FOR SHARE"
                ),
                {"oid": str(order_id)},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("order not found")
        if row[0] != "open":
            raise OrderStateError(
                f"Order is already {row[0]}. Reload it to see its current status."
            )
        lines = await self._lines(order_id)
        required = order_total_exact(lines) > APPROVAL_THRESHOLD
        version = int(row[2])
        active_series = (
            await self._session.execute(
                text(
                    "SELECT active FROM number_series WHERE company_id = :cid AND doc_type = :doc"
                ),
                {"cid": str(row[1]), "doc": _DOC_TYPE},
            )
        ).first()
        return {
            "has_items": bool(lines),
            "approval_required": required,
            "approval_available": required
            and await self._approved_request(order_id, policy.tenant_id, version) is not None,
            "numbering_available": active_series is None or bool(active_series[0]),
            "draft_version": version,
            "edit_available": not await self._has_active_approval(order_id, version),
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
        time (its own choke point); Sales reads the DECISION — tenant-scoped
        (RLS applies), subject-bound to THIS order, naming the Sales manage
        permission. A pending/rejected/mismatched request never licenses
        confirmation. Raw-SQL read of the Core-owned ``approvals`` table is
        the established cross-tier read pattern (RLS is the access boundary).
        """
        row = (
            await self._session.execute(
                text(
                    "SELECT status, subject_type, subject_id, permission"
                    " FROM approvals WHERE id = :aid AND tenant_id = :tid"
                    f" AND {APPROVAL_DRAFT_MATCH}"
                ),
                {
                    "aid": str(approval_request_id),
                    "tid": str(tenant_id),
                    "oid": str(order_id),
                    "version": str(draft_version),
                },
            )
        ).first()
        if row is None:
            raise OrderError("Approval request not found for this draft version.")
        status, subject_type, subject_id, permission = row
        if (
            str(status) != "approved"
            or str(subject_type) != "sales.order"
            or str(subject_id) != str(order_id)
            or str(permission) != ORDER_MANAGE
        ):
            raise OrderError("order requires an approved approval request for this order")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.sales.order_approval_checked",
            resource_type="sales_order",
            resource_id=str(order_id),
            context={"approval_request_id": str(approval_request_id)},
        )

    async def deliver_order(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        order_id: UUID,
    ) -> None:
        """Deliver a confirmed order; emit the inventory HANDOFF contract event."""
        _require(policy, ORDER_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE sales_orders SET status = 'delivered', delivered_at = NOW()"
                " WHERE id = :oid AND status = 'confirmed'"
            ),
            {"oid": str(order_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status FROM sales_orders WHERE id = :oid"),
                    {"oid": str(order_id)},
                )
            ).first()
            if existing is None:
                raise OrderNotFoundError("order not found")
            raise OrderStateError(f"order is {existing[0]}; only confirmed orders deliver")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.sales.order_delivered",
            resource_type="sales_order",
            resource_id=str(order_id),
        )
        await emit_sales_event(
            self._session,
            name="sales.order.delivered",
            tenant_id=tenant_id,
            actor=actor,
            payload={"order_id": str(order_id)},
        )
        await emit_sales_event(
            self._session,
            name="sales.order.inventory-handoff",
            tenant_id=tenant_id,
            actor=actor,
            payload={"order_id": str(order_id)},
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
        """Cancel an OPEN order (one-way; confirmed orders are never cancelled
        by this primitive — reversal semantics belong to later phases)."""
        _require(policy, ORDER_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE sales_orders SET status = 'cancelled', cancelled_at = NOW()"
                " WHERE id = :oid AND status = 'open'"
            ),
            {"oid": str(order_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status FROM sales_orders WHERE id = :oid"),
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
            action="corebase.sales.order_cancelled",
            resource_type="sales_order",
            resource_id=str(order_id),
        )
        await emit_sales_event(
            self._session,
            name="sales.order.cancelled",
            tenant_id=tenant_id,
            actor=actor,
            payload={"order_id": str(order_id)},
        )

    async def _order_party(self, order_id: UUID) -> UUID:
        row = (
            await self._session.execute(
                text("SELECT customer_party_id FROM sales_orders WHERE id = :oid"),
                {"oid": str(order_id)},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("order not found")
        return UUID(str(row[0]))

    async def _lines(self, order_id: UUID) -> list[dict[str, Any]]:
        """Order lines with exact decimal STRINGS (API/out rendering contract;
        internal math re-parses via ``Decimal(str(...))`` — exact either way)."""
        rows = (
            await self._session.execute(
                text(
                    "SELECT product_code, unit_of_measure, quantity, unit_price"
                    " FROM sales_order_lines WHERE order_id = :oid"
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

    async def get_order(self, order_id: UUID, *, for_share: bool = False) -> dict[str, Any] | None:
        lock = " FOR SHARE" if for_share else ""
        row = (
            await self._session.execute(
                text(f"{_ORDER_COLUMNS} WHERE id = :oid{lock}"), {"oid": str(order_id)}
            )
        ).first()
        if row is None:
            return None
        result = _row_to_dict(row)
        result["lines"] = await self._lines(order_id)
        return result

    async def list_orders(
        self, *, limit: int = 50, offset: int = 0, q: str = "", status: str | None = None
    ) -> list[dict[str, Any]]:
        clauses = []
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if status is not None:
            clauses.append("status = :status")
            params["status"] = status
        if q.strip():
            clauses.append(
                "(strpos(lower(id::text), lower(:q)) > 0 "
                "OR strpos(lower(coalesce(order_number, '')), lower(:q)) > 0 OR EXISTS "
                "(SELECT 1 FROM sales_order_lines l WHERE l.order_id = sales_orders.id "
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


_ORDER_COLUMNS = (
    "SELECT id, customer_party_id, quote_id, company_id, owner_user_id,"
    " order_number, currency, status, confirmed_at, delivered_at, cancelled_at,"
    " created_at, draft_version FROM sales_orders"
)


def _row_to_dict(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "customer_party_id": str(r[1]),
        "quote_id": str(r[2]) if r[2] is not None else None,
        "company_id": str(r[3]),
        "owner_user_id": str(r[4]) if r[4] is not None else None,
        "order_number": r[5],
        "currency": str(r[6]),
        "status": str(r[7]),
        "confirmed_at": str(r[8]) if r[8] is not None else None,
        "delivered_at": str(r[9]) if r[9] is not None else None,
        "cancelled_at": str(r[10]) if r[10] is not None else None,
        "created_at": str(r[11]),
        "draft_version": int(r[12]),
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
    "SalesOrderService",
    "order_total_exact",
    "order_total_minor",
]
