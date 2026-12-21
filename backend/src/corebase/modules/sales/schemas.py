"""Strict Pydantic schemas for the Sales module (exact decimal strings)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput


def _non_neg_decimal(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec < 0:
        raise ValueError("Value cannot be negative.")
    return format(dec, "f")


def _pos_decimal(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec <= 0:
        raise ValueError("Value must be positive.")
    return format(dec, "f")


def _tax_rate_decimal(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec < 0 or dec > 100:
        raise ValueError("Tax rate must be between 0 and 100.")
    return format(dec, "f")


class SalesLineInput(StrictInput):
    product_id: UUID | None = None
    item_code: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=1, max_length=300)
    unit: str = Field(default="EA", min_length=1, max_length=24)
    quantity: str
    unit_price: str
    discount_percent: str = "0"
    tax_rate: str = "0"

    @field_validator("quantity")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        return _pos_decimal(v)

    @field_validator("unit_price")
    @classmethod
    def _v_price(cls, v: str) -> str:
        return _non_neg_decimal(v)

    @field_validator("discount_percent", "tax_rate")
    @classmethod
    def _v_tax(cls, v: str) -> str:
        return _tax_rate_decimal(v)


class SalesLineOut(StrictOutput):
    id: UUID
    line_no: int
    product_id: UUID | None = None
    item_code: str | None
    description: str
    unit: str
    quantity: Decimal
    unit_price: Decimal
    discount_percent: Decimal = Decimal("0")
    tax_rate: Decimal
    line_subtotal: Decimal
    line_tax: Decimal
    line_total: Decimal

    @field_serializer(
        "quantity",
        "unit_price",
        "discount_percent",
        "tax_rate",
        "line_subtotal",
        "line_tax",
        "line_total",
    )
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class PriceCreate(StrictInput):
    party_id: UUID
    item_code: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=250)
    unit: str = Field(default="EA", min_length=1, max_length=24)
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    unit_price: str

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("unit_price")
    @classmethod
    def _v_price(cls, v: str) -> str:
        return _non_neg_decimal(v)


class PriceOut(StrictOutput):
    id: UUID
    party_id: UUID
    item_code: str
    description: str
    unit: str
    currency: str
    unit_price: Decimal
    is_active: bool
    version: int
    created_at: datetime

    @field_serializer("unit_price")
    def _ser_price(self, v: Decimal) -> str:
        return format(v, "f")


class QuotationCreate(StrictInput):
    company_id: UUID
    party_id: UUID
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[SalesLineInput] = Field(min_length=1, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str) -> str:
        return normalize_currency(v)


class QuotationUpdate(StrictInput):
    version: int = Field(ge=1)
    party_id: UUID | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[SalesLineInput] | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str | None) -> str | None:
        return normalize_currency(v) if v is not None else None


class QuotationOut(StrictOutput):
    id: UUID
    company_id: UUID
    party_id: UUID
    reference: str
    currency: str
    status: str
    valid_until: date | None
    notes: str | None
    subtotal: Decimal
    tax_total: Decimal
    grand_total: Decimal
    version: int
    created_at: datetime
    lines: list[SalesLineOut] = Field(default_factory=list)

    @field_serializer("subtotal", "tax_total", "grand_total")
    def _ser_totals(self, v: Decimal) -> str:
        return format(v, "f")


class OrderCreate(StrictInput):
    company_id: UUID
    party_id: UUID
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[SalesLineInput] = Field(min_length=1, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str) -> str:
        return normalize_currency(v)


class OrderUpdate(StrictInput):
    version: int = Field(ge=1)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[SalesLineInput] | None = Field(default=None, min_length=1, max_length=200)


class OrderOut(StrictOutput):
    id: UUID
    company_id: UUID
    party_id: UUID
    source_quotation_id: UUID | None
    order_number: str | None
    currency: str
    status: str
    notes: str | None
    subtotal: Decimal
    tax_total: Decimal
    grand_total: Decimal
    confirmed_at: datetime | None
    delivered_at: datetime | None
    version: int
    created_at: datetime
    lines: list[SalesLineOut] = Field(default_factory=list)

    @field_serializer("subtotal", "tax_total", "grand_total")
    def _ser_totals(self, v: Decimal) -> str:
        return format(v, "f")
