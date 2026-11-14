"""Sales quote service — §30 Sales row ("Quotes → orders").

A quote is a priced offer anchored to Foundation Party identity, with exact
decimal lines (INV-09). Lifecycle is explicit and one-way:
``open → converted`` (CHECK-enforced in migration 0008, not just code).
Conversion is performed by :meth:`SalesOrderService.create_order`, which
records provenance on BOTH sides inside ONE transaction: the order row and
the quote's conversion markers commit atomically, so a conversion race
cannot double-convert (the second writer violates the quote-status pairing
CHECK / its own UPDATE guard) and a rollback cannot half-convert.
"""

import json
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

from .events import emit_sales_event
from .pricing import validate_price_input

QUOTE_READ = "corebase.sales.quote.read"
QUOTE_MANAGE = "corebase.sales.quote.manage"

_MAX_TEXT = 300
_CURRENCY_LENGTH = 3


class QuoteError(ValueError):
    """A quote request violates the Sales quote contract."""


class QuoteNotFoundError(QuoteError):
    """Referenced quote is invisible in this tenant (no cross-tenant oracle)."""


class QuoteStateError(QuoteError):
    """The quote is not in the state the request requires (409 semantics)."""


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise QuoteError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise QuoteError(f"{field} exceeds {max_length} characters")
    return value


def _check_currency(currency: str) -> str:
    if len(currency) != _CURRENCY_LENGTH or not currency.isascii() or not currency.isalpha():
        raise QuoteError("currency must be an ISO 4217 alpha-3 code")
    return currency.upper()


def _parse_exact(raw: object, *, field: str) -> Decimal:
    """Parse a line amount: exact decimal string or Decimal — never float.

    Hostile-input boundary (M-NEW discipline): the type contract is enforced
    HERE with the same predicate the exactness validator applies, so a bool
    or float can never smuggle non-exact input through.
    """
    if isinstance(raw, bool | float) or not isinstance(raw, str | Decimal):
        raise QuoteError(f"line {field} must be an exact decimal string or Decimal")
    if isinstance(raw, str):
        try:
            value = Decimal(raw)
        except (InvalidOperation, ValueError) as exc:
            raise QuoteError(f"line {field} must be a decimal string") from exc
    else:
        value = raw
    if not value.is_finite():
        raise QuoteError(f"line {field} must be finite")
    return value


class SalesQuoteService:
    """Quote capture with exact decimal lines."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _require_active_party(self, party_id: UUID, *, field: str) -> None:
        active = (
            await self._session.execute(
                text("SELECT 1 FROM parties WHERE id = :pid AND deactivated_at IS NULL"),
                {"pid": str(party_id)},
            )
        ).first()
        if active is None:
            raise QuoteError(f"referenced {field} not found in this tenant")

    async def create_quote(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        party_id: UUID,
        currency: str,
        contact_party_id: UUID | None = None,
        owner_user_id: UUID | None = None,
        lines: list[dict[str, Any]] | None = None,
        request_key: UUID | None = None,
    ) -> UUID:
        """Create an open quote; optional priced lines in the same tx."""
        _require(policy, QUOTE_MANAGE)
        currency = _check_currency(currency)
        checked_lines = [self._check_line(line) for line in (lines or [])]
        quote_id = uuid4()
        if request_key is not None:
            # Keep this namespace stable so a retry can find the original document.
            quote_id = uuid5(
                NAMESPACE_URL,
                json.dumps(
                    ["corebase.sales.quote.create.v1", str(tenant_id), actor_id, str(request_key)],
                    separators=(",", ":"),
                ),
            )
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": str(quote_id)},
            )
            existing = await self.get_quote(quote_id, for_share=True)
            if existing is not None:
                if existing["version"] != 1:
                    raise QuoteStateError(
                        "This quotation was saved and has since changed. Check the quotation list."
                    )
                if (
                    existing["party_id"] != str(party_id)
                    or existing["contact_party_id"]
                    != (str(contact_party_id) if contact_party_id else None)
                    or existing["owner_user_id"] != (str(owner_user_id) if owner_user_id else None)
                    or existing["currency"] != currency
                    or existing["lines"]
                    != [{key: str(value) for key, value in line.items()} for line in checked_lines]
                ):
                    raise QuoteStateError("This save request belongs to a different quotation.")
                return quote_id
        await self._require_active_party(party_id, field="party")
        if contact_party_id is not None:
            await self._require_active_party(contact_party_id, field="contact party")
        await self._session.execute(
            text(
                "INSERT INTO sales_quotes (id, tenant_id, party_id, contact_party_id,"
                " owner_user_id, currency, status)"
                " VALUES (:id, :tid, :pid, :cid, :oid, :ccy, 'open')"
            ),
            {
                "id": str(quote_id),
                "tid": str(tenant_id),
                "pid": str(party_id),
                "cid": str(contact_party_id) if contact_party_id else None,
                "oid": str(owner_user_id) if owner_user_id else None,
                "ccy": currency,
            },
        )
        for position, line in enumerate(checked_lines, start=1):
            await self._session.execute(
                text(
                    "INSERT INTO sales_quote_lines"
                    " (id, tenant_id, quote_id, product_code, unit_of_measure,"
                    " quantity, unit_price, position)"
                    " VALUES (:id, :tid, :qid, :pc, :uom, :qty, :price, :position)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "qid": str(quote_id),
                    "position": position,
                    "pc": line["product_code"],
                    "uom": line["unit_of_measure"],
                    "qty": line["quantity"],
                    "price": line["unit_price"],
                },
            )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.sales.quote_created",
            resource_type="sales_quote",
            resource_id=str(quote_id),
            context={"party_id": str(party_id), "line_count": str(len(checked_lines))},
        )
        await emit_sales_event(
            self._session,
            name="sales.quote.created",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "quote_id": str(quote_id),
                "party_id": str(party_id),
                "line_count": len(checked_lines),
            },
        )
        return quote_id

    async def update_quote(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        quote_id: UUID,
        expected_version: int,
        party_id: UUID,
        currency: str,
        lines: list[dict[str, Any]],
    ) -> None:
        """Replace an open quotation atomically; stale editors cannot overwrite it.

        Conversion acquires the same parent lock before reading lines. Header,
        lines, version, audit and event all share the caller's transaction.
        """
        _require(policy, QUOTE_MANAGE)
        row = (
            await self._session.execute(
                text("SELECT status, version FROM sales_quotes WHERE id = :qid FOR UPDATE"),
                {"qid": str(quote_id)},
            )
        ).first()
        if row is None:
            raise QuoteNotFoundError("quote not found")
        if row[0] != "open":
            raise QuoteStateError("This quotation has been converted and can no longer be edited.")
        if row[1] != expected_version:
            raise QuoteStateError(
                "This quotation was changed by someone else. Reload it before saving."
            )
        if not 1 <= len(lines) <= 200:
            raise QuoteError("A quotation needs between 1 and 200 lines.")
        checked = [self._check_line(line) for line in lines]
        currency = _check_currency(currency)
        await self._require_active_party(party_id, field="party")
        await self._session.execute(
            text(
                "UPDATE sales_quotes SET party_id = :pid, currency = :ccy, version = version + 1 "
                "WHERE id = :qid"
            ),
            {"pid": str(party_id), "ccy": currency, "qid": str(quote_id)},
        )
        await self._session.execute(
            text("DELETE FROM sales_quote_lines WHERE quote_id = :qid"), {"qid": str(quote_id)}
        )
        for position, line in enumerate(checked, start=1):
            await self._session.execute(
                text(
                    "INSERT INTO sales_quote_lines "
                    "(id, tenant_id, quote_id, product_code, unit_of_measure,"
                    " quantity, unit_price, position) "
                    "VALUES (:id, :tid, :qid, :pc, :uom, :qty, :price, :position)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "qid": str(quote_id),
                    "position": position,
                    "pc": line["product_code"],
                    "uom": line["unit_of_measure"],
                    "qty": line["quantity"],
                    "price": line["unit_price"],
                },
            )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.sales.quote_updated",
            resource_type="sales_quote",
            resource_id=str(quote_id),
            context={"version": str(expected_version + 1), "line_count": str(len(checked))},
        )
        await emit_sales_event(
            self._session,
            name="sales.quote.updated",
            tenant_id=tenant_id,
            actor=actor,
            payload={"quote_id": str(quote_id), "version": expected_version + 1},
        )

    def _check_line(self, line: dict[str, Any]) -> dict[str, Any]:
        """Validate one priced line (exact decimals; shared by quote/order).

        Accepts exact decimal STRINGS (the API boundary normalizes to these)
        or Decimals (direct service use). Floats/bools are rejected — INV-09.
        """
        product_code = line.get("product_code")
        if not isinstance(product_code, str):
            raise QuoteError("line product_code must be a string")
        product_code = _check_text(product_code, field="product_code", max_length=100)
        uom = line.get("unit_of_measure")
        if not isinstance(uom, str):
            raise QuoteError("line unit_of_measure must be a string")
        uom = _check_text(uom, field="unit_of_measure", max_length=50)
        quantity = _parse_exact(line.get("quantity"), field="quantity")
        unit_price = _parse_exact(line.get("unit_price"), field="unit_price")
        checked_price, checked_qty = validate_price_input(unit_price, quantity)
        return {
            "product_code": product_code,
            "unit_of_measure": uom,
            "quantity": checked_qty,
            "unit_price": checked_price,
        }

    async def get_quote(self, quote_id: UUID, *, for_share: bool = False) -> dict[str, Any] | None:
        lock = " FOR SHARE" if for_share else ""
        row = (
            await self._session.execute(
                text(f"{_QUOTE_COLUMNS} WHERE id = :qid{lock}"), {"qid": str(quote_id)}
            )
        ).first()
        if row is None:
            return None
        result = _row_to_dict(row)
        result["lines"] = await self._lines(quote_id)
        return result

    async def list_quotes(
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
                "(SELECT 1 FROM sales_quote_lines l WHERE l.quote_id = sales_quotes.id "
                "AND strpos(lower(l.product_code), lower(:q)) > 0))"
            )
            params["q"] = q.strip()
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        rows = (
            await self._session.execute(
                text(
                    f"{_QUOTE_COLUMNS}{where} ORDER BY created_at ASC, id ASC "
                    "LIMIT :limit OFFSET :offset"
                ),
                params,
            )
        ).all()
        return [_row_to_dict(r) for r in rows]

    async def _lines(self, quote_id: UUID) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT product_code, unit_of_measure, quantity, unit_price"
                    " FROM sales_quote_lines WHERE quote_id = :qid"
                    " ORDER BY position ASC"
                ),
                {"qid": str(quote_id)},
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

    async def mark_converted(
        self, *, tenant_id: UUID, actor: Any, quote_id: UUID, order_id: UUID
    ) -> None:
        """Record the ONE-WAY conversion of an open quote to an order.

        Called by :class:`SalesOrderService` inside the SAME transaction that
        inserts the order (atomic provenance, ADR-0005 coherence). The
        conditional UPDATE is the concurrency guard: two concurrent
        conversions of one quote cannot both win — the loser sees the quote
        already converted and fails with :class:`QuoteStateError`.
        """
        result = await self._session.execute(
            text(
                "UPDATE sales_quotes SET status = 'converted', version = version + 1,"
                " converted_order_id = :oid, converted_at = NOW()"
                " WHERE id = :qid AND status = 'open'"
            ),
            {"qid": str(quote_id), "oid": str(order_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status, converted_order_id FROM sales_quotes WHERE id = :qid"),
                    {"qid": str(quote_id)},
                )
            ).first()
            if existing is None:
                raise QuoteNotFoundError("quote not found")
            raise QuoteStateError(
                f"quote is already {existing[0]}"
                + (f" (order {existing[1]})" if existing[1] is not None else "")
            )
        await emit_sales_event(
            self._session,
            name="sales.quote.converted",
            tenant_id=tenant_id,
            actor=actor,
            payload={"quote_id": str(quote_id), "order_id": str(order_id)},
        )


_QUOTE_COLUMNS = (
    "SELECT id, party_id, contact_party_id, owner_user_id, currency, status,"
    " converted_order_id, converted_at, created_at, version FROM sales_quotes"
)


def _row_to_dict(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "party_id": str(r[1]),
        "contact_party_id": str(r[2]) if r[2] is not None else None,
        "owner_user_id": str(r[3]) if r[3] is not None else None,
        "currency": str(r[4]),
        "status": str(r[5]),
        "converted_order_id": str(r[6]) if r[6] is not None else None,
        "converted_at": str(r[7]) if r[7] is not None else None,
        "created_at": str(r[8]),
        "version": int(r[9]),
    }


__all__ = [
    "QUOTE_MANAGE",
    "QUOTE_READ",
    "QuoteError",
    "QuoteNotFoundError",
    "QuoteStateError",
    "SalesQuoteService",
]
