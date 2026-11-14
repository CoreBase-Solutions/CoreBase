"""Inventory exact-quantity validation — §30 Inventory row (INV-09 discipline).

Stock quantities reuse the Foundation's exact-decimal discipline: floats and
bools are rejected outright (exactness already lost), magnitude gates fire
BEFORE any context-sensitive quantize, and the scale check runs in a pinned
LOCAL context so a hostile ambient Decimal context can never raise or
distort the outcome. The bound is NUMERIC(20,6) — the same capacity the
Money persistence mapping established (14 integer digits + 6 fractional).
"""

from decimal import Decimal, localcontext

from .models import QTY_INTEGER_DIGITS, QTY_PRECISION, QTY_SCALE


class QuantityError(ValueError):
    """A quantity violates the exact-decimal contract."""


def _check_exact_positive(
    value: Decimal | float | bool,
    *,
    field: str,
) -> Decimal:
    """Canonical exact-positive-decimal invariant (M-1/M-NEW discipline)."""
    if isinstance(value, bool | float) or not isinstance(value, Decimal):
        raise QuantityError(f"{field} must be an exact Decimal (no floats)")
    if not value.is_finite() or value <= 0:
        raise QuantityError(f"{field} must be a finite positive decimal")
    if value.adjusted() >= QTY_INTEGER_DIGITS:
        raise QuantityError(
            f"{field} exceeds the {QTY_INTEGER_DIGITS}-digit integer"
            f" magnitude of NUMERIC({QTY_PRECISION}, {QTY_SCALE})"
        )
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, QTY_PRECISION + QTY_SCALE)
        quantized = value.quantize(Decimal(1).scaleb(-QTY_SCALE))
    if quantized != value:
        raise QuantityError(f"{field} exceeds the {QTY_SCALE}-digit quantity scale")
    return quantized


def _check_exact_nonnegative(
    value: Decimal | float | bool,
    *,
    field: str,
) -> Decimal:
    """Exact non-negative variant (reorder points may be zero or negative)."""
    if isinstance(value, bool | float) or not isinstance(value, Decimal):
        raise QuantityError(f"{field} must be an exact Decimal (no floats)")
    if not value.is_finite():
        raise QuantityError(f"{field} must be a finite decimal")
    if value.adjusted() >= QTY_INTEGER_DIGITS:
        raise QuantityError(
            f"{field} exceeds the {QTY_INTEGER_DIGITS}-digit integer"
            f" magnitude of NUMERIC({QTY_PRECISION}, {QTY_SCALE})"
        )
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, QTY_PRECISION + QTY_SCALE)
        quantized = value.quantize(Decimal(1).scaleb(-QTY_SCALE))
    if quantized != value:
        raise QuantityError(f"{field} exceeds the {QTY_SCALE}-digit quantity scale")
    return quantized


__all__ = [
    "QuantityError",
    "_check_exact_nonnegative",
    "_check_exact_positive",
]
