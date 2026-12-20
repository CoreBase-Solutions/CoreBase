"""Exact monetary value object (INV-04: never use float for money)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MONEY_SCALE = Decimal("0.000001")

_CURRENCY_MINOR_UNITS: dict[str, int] = {
    "JPY": 0,
    "KRW": 0,
    "VND": 0,
    "KWD": 3,
    "BHD": 3,
    "OMR": 3,
    "JOD": 3,
}


def quantize_currency(amount: Decimal, currency: str = "AZN") -> Decimal:
    """Round a monetary total/tax/payment to its ISO-4217 minor unit (0.01 for AZN/USD/EUR)
    using ROUND_HALF_UP, then express at ``MONEY_SCALE`` for NUMERIC(20,6) storage."""
    minor_digits = _CURRENCY_MINOR_UNITS.get(currency.strip().upper(), 2)
    step = Decimal(1) / (Decimal(10) ** minor_digits)
    return amount.quantize(step, rounding=ROUND_HALF_UP).quantize(MONEY_SCALE)


def parse_exact_decimal(value: Decimal | int | str) -> Decimal:
    """Convert an exact value to Decimal, strictly rejecting float."""
    if isinstance(value, bool | float):
        raise TypeError("Monetary and quantity values must be Decimal, int, or str — never float.")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal value: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError("Decimal value must be finite.")
    return dec


def normalize_currency(currency: str) -> str:
    code = currency.strip().upper()
    if len(code) != 3 or not code.isascii() or not code.isalpha():
        raise ValueError(f"Invalid ISO-4217 currency code: {currency!r}")
    return code


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        dec = parse_exact_decimal(self.amount).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
        cur = normalize_currency(self.currency)
        object.__setattr__(self, "amount", dec)
        object.__setattr__(self, "currency", cur)

    @classmethod
    def of(cls, amount: Decimal | int | str, currency: str) -> Money:
        return cls(amount=parse_exact_decimal(amount), currency=currency)

    def _check_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise ValueError(f"Currency mismatch: {self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._check_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._check_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def multiply(self, factor: Decimal | int | str) -> Money:
        return Money(self.amount * parse_exact_decimal(factor), self.currency)

    def to_string(self) -> str:
        return format(self.amount, "f")
