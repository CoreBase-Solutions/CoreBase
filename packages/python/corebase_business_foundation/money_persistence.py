"""Money persistence mapping — Phase 2 (ADR-0019 §2.2, INV-09).

The ``Money`` value object (``corebase_contracts.money``) is the in-code
authority and is NOT modified. This module is only the DB mapping:

- monetary columns are ``NUMERIC(20, 6)`` with an ISO 4217 ``CHAR(3)`` code
  (ARCHITECTURE.md §19.1) — never float, never float8 columns;
- the boundary conversion is exact: ``Decimal`` ↔ integer minor units with an
  explicit rounding mode taken from the Money value object;
- binary floats are REJECTED at the boundary (they cannot represent monetary
  values exactly — INV-09); ``bool`` is rejected too (it is an ``int`` subclass);
- no monetary arithmetic lives here: arithmetic stays on integer minor units
  in ``corebase_contracts.money``. This module only converts representations.

The DDL for the persistence convention is declared in migration 0006
(``ck_money_columns_currency_format`` discipline applies to every future
monetary column, enforced by migration/invariant review).
"""

from decimal import Decimal

from corebase_contracts import Money, RoundingMode

#: ARCHITECTURE.md §19.1 — the canonical monetary column scale.
MONEY_PRECISION = 20
MONEY_SCALE = 6

_ROUNDING_MAP: dict[RoundingMode, str] = {
    "half-up": "ROUND_HALF_UP",
    "half-even": "ROUND_HALF_EVEN",
    "half-down": "ROUND_HALF_DOWN",
    "floor": "ROUND_FLOOR",
    "ceil": "ROUND_CEILING",
}


class MoneyPersistenceError(ValueError):
    """A value cannot be mapped exactly to/from the money persistence format."""


def amount_to_money(amount: Decimal | float | bool, currency: str) -> Money:
    """Map a stored ``NUMERIC(20,6)`` amount to a ``Money`` value object.

    Exact for every value with at most 6 fractional digits (the column scale
    guarantees this for data written through the persistence convention).
    Floats are rejected: a float input has already lost exactness — refusing
    it here keeps INV-09 end-to-end.
    """
    if isinstance(amount, bool | float) or not isinstance(amount, Decimal):
        raise MoneyPersistenceError(
            "money persistence accepts only exact Decimal amounts; floats are forbidden (INV-09)"
        )
    scaled = amount.scaleb(MONEY_SCALE)
    minor = int(scaled.to_integral_value(rounding="ROUND_HALF_UP"))
    if scaled != Decimal(minor):
        raise MoneyPersistenceError(
            f"amount {amount} exceeds the {MONEY_SCALE}-digit money scale; "
            "refusing to silently round stored data"
        )
    return Money(minor_units=minor, currency=currency.upper(), rounding_mode="half-up")


def money_to_amount(money: Money) -> Decimal:
    """Map a ``Money`` value object to the exact ``NUMERIC(20,6)`` amount.

    Integer minor units / 10^6 is exact in decimal arithmetic — no rounding,
    no float, no precision loss. The result is quantized to the canonical
    scale so all stored amounts carry the same exponent.
    """
    # ``minor_units`` is int-validated by the Money model itself (floats and
    # bools are rejected at that boundary) — no re-check needed here.
    amount = (Decimal(money.minor_units) / Decimal(10) ** MONEY_SCALE).quantize(
        Decimal(1).scaleb(-MONEY_SCALE)
    )
    return amount


def quantize_amount(value: Decimal | float | bool, mode: RoundingMode) -> Decimal:
    """Quantize an arbitrary exact decimal to the canonical money scale.

    Used for derived amounts that legitimately need rounding (allocations,
    unit-price extensions in later modules). The rounding mode is explicit —
    never implicit float coercion. Crosses into minor units via the SAME
    rounding modes as ``corebase_contracts.quantize_minor``.
    """
    if isinstance(value, bool | float):
        raise MoneyPersistenceError(
            "only Decimal values may be quantized; floats are forbidden (INV-09)"
        )
    return value.quantize(Decimal(1).scaleb(-MONEY_SCALE), rounding=_ROUNDING_MAP[mode])


__all__ = [
    "MONEY_PRECISION",
    "MONEY_SCALE",
    "MoneyPersistenceError",
    "amount_to_money",
    "money_to_amount",
    "quantize_amount",
]
