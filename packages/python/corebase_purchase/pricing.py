"""Purchase exact-decimal validation — §30 Purchase row (exact monetary data).

ERP purchase pricing, NOT platform monetization (ADR-0018 §5 defers how
CoreBase itself is sold; §10 forbids commercial entitlement engines here —
none exist: no subscriptions, no payment providers, no entitlement math).

Model: the canonical exact-positive-decimal invariant shared by every
Purchase money/quantity column — NUMERIC(20,6) + ISO currency (INV-09).
The same M-1/M-2/M-NEW discipline Sales established, applied to Purchase
bounds: floats/bools are rejected outright (exactness already lost);
magnitude gates fire BEFORE any context-sensitive quantize; the scale check
runs in a pinned LOCAL context so the host Decimal context can never raise
or distort the outcome.
"""

from decimal import Decimal, localcontext

from .models import MONEY_INTEGER_DIGITS, MONEY_PRECISION, MONEY_SCALE

_CURRENCY_LENGTH = 3


class PurchasePricingError(ValueError):
    """A Purchase amount violates the exact-decimal contract."""


def _check_currency(currency: str) -> str:
    if len(currency) != _CURRENCY_LENGTH or not currency.isascii() or not currency.isalpha():
        raise PurchasePricingError("currency must be an ISO 4217 alpha-3 code")
    return currency.upper()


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
        raise PurchasePricingError(f"{field} must be an exact Decimal (no floats)")
    if not value.is_finite() or value <= 0:
        raise PurchasePricingError(f"{field} must be a finite positive decimal")
    if value.adjusted() >= MONEY_INTEGER_DIGITS:
        raise PurchasePricingError(
            f"{field} exceeds the {MONEY_INTEGER_DIGITS}-digit integer"
            f" magnitude of NUMERIC({MONEY_PRECISION}, {MONEY_SCALE})"
        )
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, MONEY_PRECISION + MONEY_SCALE)
        quantized = value.quantize(Decimal(1).scaleb(-MONEY_SCALE))
    if quantized != value:
        raise PurchasePricingError(f"{field} exceeds the {MONEY_SCALE}-digit money scale")
    return quantized


def validate_purchase_input(
    unit_price: Decimal | float | bool,
    quantity: Decimal | float | bool,
) -> tuple[Decimal, Decimal]:
    """Validate a (unit_price, quantity) pair for Purchase lines.

    Pure domain function (no I/O) so API schema validators and services run
    the identical invariant.
    """
    return (
        _check_exact_positive(unit_price, field="unit_price"),
        _check_exact_positive(quantity, field="quantity"),
    )


__all__ = [
    "PurchasePricingError",
    "validate_purchase_input",
]
