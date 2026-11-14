"""Money value object — INV-09 (never floating-point).

Contract ported from packages/contracts/src/money/index.ts with intent
preserved: ISO 4217 currency code, integer minor units, explicit closed
rounding-mode set. Python's int-backed minor units plus a boundary validator
that rejects bools and floats guarantee no float crosses into Money.

The persistence mapping (Phase 1) is NUMERIC(20,6) per ARCHITECTURE.md §19.1;
this contract is the in-code authority that property tests exercise.
"""

import re
from decimal import (
    ROUND_CEILING,
    ROUND_FLOOR,
    ROUND_HALF_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Decimal,
)
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]

RoundingMode = Literal["half-up", "half-even", "half-down", "floor", "ceil"]

_ROUNDING_MAP = {
    "half-up": ROUND_HALF_UP,
    "half-even": ROUND_HALF_EVEN,
    "half-down": ROUND_HALF_DOWN,
    "floor": ROUND_FLOOR,
    "ceil": ROUND_CEILING,
}

_DECIMAL_RE = re.compile(r"^-?\d+(\.\d+)?$")


class Money(BaseModel):
    """Amount in integer minor units plus ISO 4217 currency (INV-09)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    #: Amount in minor units (cents). Negative allowed (credits). Bool rejected.
    minor_units: int
    currency: CurrencyCode
    #: Rounding rule applied for derived amounts in this currency.
    rounding_mode: RoundingMode = "half-up"

    @field_validator("minor_units", mode="before")
    @classmethod
    def _reject_float_and_bool(cls, v: object) -> object:
        if isinstance(v, (bool, float)):
            raise ValueError("money uses integer minor units; floats are forbidden (INV-09)")
        return v


class MoneyError(ValueError):
    """Raised for invalid money values or cross-currency operations."""


def parse_money(input_: object) -> Money:
    """Parse an unknown value into Money, rejecting floats and mismatches."""
    if isinstance(input_, Money):
        return input_
    try:
        return Money.model_validate(input_)
    except Exception as exc:
        raise MoneyError(f"invalid money value: {exc}") from exc


def money_from_string(decimal_string: str, currency: str) -> Money:
    """Parse a decimal string like ``12.34`` into Money for a 2-decimal currency.

    Semantics preserved from the TypeScript port: exactly 2 fractional digits
    are accepted; anything else is rejected (no silent scaling).
    """
    if not _DECIMAL_RE.match(decimal_string):
        raise MoneyError(f"not a decimal string: {decimal_string}")
    if "." not in decimal_string or len(decimal_string.split(".")[1]) != 2:
        raise MoneyError(f"expected exactly 2 minor units for {currency}: {decimal_string}")
    int_part, frac_part = decimal_string.split(".")
    sign = -1 if decimal_string.startswith("-") else 1
    minor = abs(int(int_part)) * 100 + int(frac_part)
    return Money(minor_units=sign * minor, currency=currency, rounding_mode="half-up")


def add_money(a: Money, b: Money) -> Money:
    """Arithmetically safe addition of same-currency Money values."""
    if a.currency != b.currency:
        raise MoneyError(f"currency mismatch: {a.currency} vs {b.currency}")
    return a.model_copy(update={"minor_units": a.minor_units + b.minor_units})


def subtract_money(a: Money, b: Money) -> Money:
    """Subtraction of same-currency Money values (symmetric to add_money)."""
    if a.currency != b.currency:
        raise MoneyError(f"currency mismatch: {a.currency} vs {b.currency}")
    return a.model_copy(update={"minor_units": a.minor_units - b.minor_units})


def compare_money(a: Money, b: Money) -> int:
    """Compare two Money values of the same currency: -1, 0, or 1."""
    if a.currency != b.currency:
        raise MoneyError(f"currency mismatch: {a.currency} vs {b.currency}")
    if a.minor_units == b.minor_units:
        return 0
    return -1 if a.minor_units < b.minor_units else 1


def quantize_minor(value: Decimal, mode: RoundingMode) -> int:
    """Round a Decimal to integer minor units using the declared rounding mode.

    Phase 1 derived-amount computations (tax proration, FX allocation) must
    pick their rounding rule per currency from this closed set (§7.2).
    """
    q = Decimal("1")
    return int(Decimal(value).quantize(q, rounding=_ROUNDING_MAP[mode]))


__all__ = [
    "CurrencyCode",
    "Money",
    "MoneyError",
    "RoundingMode",
    "add_money",
    "compare_money",
    "money_from_string",
    "parse_money",
    "quantize_minor",
    "subtract_money",
]
