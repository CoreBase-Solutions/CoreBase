"""Sales pricing — §30 Sales row ("pricing") on Foundation identity.

ERP sales pricing, NOT platform monetization (ADR-0018 §5 defers how
CoreBase itself is sold; §10 forbids commercial entitlement engines here —
none exist: no subscriptions, no payment providers, no entitlement math).

Model: per-(party, product) ACTIVE price rows in ``sales_price_books`` —
open product vocabulary (§12: no catalog enums in shared layers), exact
``NUMERIC(20,6)`` + ISO currency (INV-09). Resolution contract:

- Decimal-only: floats/bools are rejected outright (exactness already lost);
- quantity must be a finite positive Decimal; prices are strictly positive;
- single ACTIVE row per (tenant, party, product) — structurally enforced by
  a partial UNIQUE index (migration 0008); historic rows are deactivated,
  never deleted (reference-data lifecycle);
- no product → ``None`` (no price is data, not an error); a missing row for
  a KNOWN product is likewise ``None`` — callers decide fallback policy;
- resolved prices are exact Decimals with at most 6 fractional digits —
  the same canonical invariant shape as CRM's deal values (M-1/M-2/M-NEW
  discipline: magnitude gate before any context-sensitive quantize, local
  context pinned, host Decimal context never authoritative).
"""

from decimal import Decimal, localcontext
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

from .events import emit_sales_event
from .models import MONEY_INTEGER_DIGITS, MONEY_PRECISION, MONEY_SCALE

PRICING_READ = "corebase.sales.pricing.read"
PRICING_MANAGE = "corebase.sales.pricing.manage"

_CURRENCY_LENGTH = 3


class PriceBookError(ValueError):
    """A price-book request violates the Sales pricing contract."""


def _check_text(value: str, *, field: str, max_length: int) -> str:
    if not value or not value.strip():
        raise PriceBookError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise PriceBookError(f"{field} exceeds {max_length} characters")
    return value


def _check_exact_positive(
    value: Decimal | float | bool,
    *,
    field: str,
) -> Decimal:
    """Canonical exact-positive-decimal invariant (M-1/M-NEW discipline).

    Rejects floats/bools outright; enforces finite/positive; enforces the
    NUMERIC(20,6) capacity with a context-independent magnitude gate BEFORE
    any quantize, then pins a local context for the scale check so the host
    Decimal context can never raise or distort the outcome.
    """
    if isinstance(value, bool | float) or not isinstance(value, Decimal):
        raise PriceBookError(f"{field} must be an exact Decimal (no floats)")
    if not value.is_finite() or value <= 0:
        raise PriceBookError(f"{field} must be a finite positive decimal")
    if value.adjusted() >= MONEY_INTEGER_DIGITS:
        raise PriceBookError(
            f"{field} exceeds the {MONEY_INTEGER_DIGITS}-digit integer"
            f" magnitude of NUMERIC({MONEY_PRECISION}, {MONEY_SCALE})"
        )
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, MONEY_PRECISION + MONEY_SCALE)
        quantized = value.quantize(Decimal(1).scaleb(-MONEY_SCALE))
    if quantized != value:
        raise PriceBookError(f"{field} exceeds the {MONEY_SCALE}-digit money scale")
    return quantized


def validate_price_input(
    unit_price: Decimal | float | bool,
    quantity: Decimal | float | bool,
) -> tuple[Decimal, Decimal]:
    """Validate a (unit_price, quantity) pair for quote/order pricing.

    Pure domain function (no I/O) so API schema validators and services run
    the identical invariant.
    """
    return (
        _check_exact_positive(unit_price, field="unit_price"),
        _check_exact_positive(quantity, field="quantity"),
    )


class PriceBookService:
    """Tenant-scoped price-book maintenance and resolution."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _lock_price(self, tenant_id: UUID, party_id: UUID, product_code: str) -> None:
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"sales.price:{tenant_id}:{party_id}:{product_code}"},
        )

    async def upsert_price(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        actor: object,
        party_id: UUID,
        product_code: str,
        unit_price: Decimal,
        currency: str,
        expected_price_id: UUID | Literal["any"] | None = "any",
    ) -> UUID:
        """Record a new ACTIVE price row, deactivating any previous one.

        Identity/versionless design: a price change is a NEW row + a
        deactivation of the old one in the same transaction — the audit log
        plus the row lifecycle tell the full price history. Conditional
        writes use the current row ID, or None when creating a new price.
        """
        _require(policy, PRICING_MANAGE)
        product_code = _check_text(product_code, field="product_code", max_length=100)
        currency = _check_currency(currency)
        price = _check_exact_positive(unit_price, field="unit_price")
        active = (
            await self._session.execute(
                text("SELECT id FROM parties WHERE id = :pid AND deactivated_at IS NULL FOR SHARE"),
                {"pid": str(party_id)},
            )
        ).first()
        if active is None:
            raise PriceBookError("referenced party not found in this tenant")
        await self._lock_price(tenant_id, party_id, product_code)
        identity = {"tid": tenant_id, "pid": party_id, "pc": product_code}
        if expected_price_id != "any":
            current_id = (
                await self._session.execute(
                    text(
                        "SELECT id FROM sales_price_books"
                        " WHERE tenant_id=:tid AND party_id=:pid AND product_code=:pc"
                        " AND deactivated_at IS NULL"
                    ),
                    identity,
                )
            ).scalar_one_or_none()
            if current_id != expected_price_id:
                raise PriceBookError(
                    "A saved price already exists for this product. Open it to make changes."
                    if expected_price_id is None
                    else "This price changed or was archived. Check the saved prices to continue."
                )
        row_id = uuid4()
        await self._session.execute(
            text(
                "UPDATE sales_price_books SET deactivated_at = NOW()"
                " WHERE tenant_id = :tid AND party_id = :pid AND product_code = :pc"
                "   AND deactivated_at IS NULL"
            ),
            identity,
        )
        await self._session.execute(
            text(
                "INSERT INTO sales_price_books"
                " (id, tenant_id, party_id, product_code, unit_price, currency)"
                " VALUES (:id, :tid, :pid, :pc, :price, :ccy)"
            ),
            {
                "id": str(row_id),
                "tid": str(tenant_id),
                "pid": str(party_id),
                "pc": product_code,
                "price": price,
                "ccy": currency,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.sales.price_updated",
            resource_type="sales_price_book",
            resource_id=str(row_id),
            context={"party_id": str(party_id), "product_code": product_code},
        )
        await emit_sales_event(
            self._session,
            name="sales.price.updated",
            tenant_id=tenant_id,
            actor=actor,  # type: ignore[arg-type]
            payload={
                "party_id": str(party_id),
                "product_code": product_code,
                "unit_price": str(price),
                "currency": currency,
            },
        )
        return row_id

    async def list_prices(
        self, *, tenant_id: UUID, party_id: UUID, q: str, limit: int, offset: int
    ) -> list[tuple[UUID, str, Decimal, str]]:
        result = await self._session.execute(
            text(
                "SELECT id, product_code, unit_price, currency FROM sales_price_books"
                " WHERE tenant_id=:tid AND party_id=:pid AND deactivated_at IS NULL"
                " AND strpos(lower(product_code), lower(:q)) > 0"
                " ORDER BY product_code LIMIT :limit OFFSET :offset"
            ),
            {"tid": tenant_id, "pid": party_id, "q": q.strip(), "limit": limit, "offset": offset},
        )
        return [
            (price_id, str(code), Decimal(str(price)), str(currency))
            for price_id, code, price, currency in result
        ]

    async def archive_price(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        actor: object,
        price_id: UUID,
    ) -> None:
        _require(policy, PRICING_MANAGE)
        row = (
            await self._session.execute(
                text(
                    "SELECT party_id, product_code FROM sales_price_books"
                    " WHERE id=:id AND tenant_id=:tid"
                ),
                {"id": price_id, "tid": tenant_id},
            )
        ).first()
        if row is None:
            return
        party_id, product_code = row
        await self._lock_price(tenant_id, party_id, product_code)
        saved = (
            await self._session.execute(
                text(
                    "UPDATE sales_price_books SET deactivated_at=NOW() WHERE id=:id"
                    " AND tenant_id=:tid AND deactivated_at IS NULL RETURNING id"
                ),
                {"id": price_id, "tid": tenant_id},
            )
        ).first()
        if saved is None:
            return
        context = {"party_id": str(party_id), "product_code": product_code}
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.sales.price_archived",
            resource_type="sales_price_book",
            resource_id=str(price_id),
            context=context,
        )
        await emit_sales_event(
            self._session,
            name="sales.price.archived",
            tenant_id=tenant_id,
            actor=actor,  # type: ignore[arg-type]
            payload={**context, "price_id": str(price_id)},
        )

    async def resolve_price(
        self,
        *,
        tenant_id: UUID,
        party_id: UUID,
        product_code: str,
    ) -> tuple[Decimal, str] | None:
        """Return the ACTIVE (unit_price, currency) for (party, product).

        ``None`` when no active row exists — absence of a price is data, not
        an error (no invented fallbacks, no silent defaults).
        """
        row = (
            await self._session.execute(
                text(
                    "SELECT unit_price, currency FROM sales_price_books"
                    " WHERE tenant_id = :tid AND party_id = :pid AND product_code = :pc"
                    "   AND deactivated_at IS NULL"
                ),
                {"tid": str(tenant_id), "pid": str(party_id), "pc": product_code},
            )
        ).first()
        if row is None:
            return None
        return (Decimal(str(row[0])), str(row[1]))


def _check_currency(currency: str) -> str:
    if len(currency) != _CURRENCY_LENGTH or not currency.isascii() or not currency.isalpha():
        raise PriceBookError("currency must be an ISO 4217 alpha-3 code")
    return currency.upper()


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


async def resolve_unit_price(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    party_id: UUID,
    product_code: str,
) -> tuple[Decimal, str] | None:
    """Module-level resolution seam: the ACTIVE (unit_price, currency).

    Thin wrapper over :meth:`PriceBookService.resolve_price` so callers that
    hold only a session can resolve prices without constructing the service
    (same ``None``-means-no-price contract).
    """
    return await PriceBookService(session).resolve_price(
        tenant_id=tenant_id,
        party_id=party_id,
        product_code=product_code,
    )


__all__ = [
    "PRICING_MANAGE",
    "PRICING_READ",
    "PriceBookError",
    "PriceBookService",
    "resolve_unit_price",
    "validate_price_input",
]
