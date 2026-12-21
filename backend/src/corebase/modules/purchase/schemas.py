"""Strict Pydantic schemas for Purchase Orders, Vendor Bills, and Payments."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

PaymentMethod = Literal["bank_transfer", "cash", "card", "other"]


class PurchaseLineInput(StrictInput):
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
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Quantity must be positive.")
        return format(dec, "f")

    @field_validator("unit_price")
    @classmethod
    def _v_price(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Unit price cannot be negative.")
        return format(dec, "f")

    @field_validator("discount_percent", "tax_rate")
    @classmethod
    def _v_tax(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0 or dec > 100:
            raise ValueError("Percentage must be between 0 and 100.")
        return format(dec, "f")


class PurchaseLineOut(StrictOutput):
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


class PurchaseOrderCreate(StrictInput):
    company_id: UUID
    party_id: UUID
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[PurchaseLineInput] = Field(min_length=1, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str) -> str:
        return normalize_currency(v)


class PurchaseOrderUpdate(StrictInput):
    version: int = Field(ge=1)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[PurchaseLineInput] | None = Field(default=None, min_length=1, max_length=200)


class PurchaseOrderReceive(StrictInput):
    delivery_note: str | None = Field(default=None, max_length=500)


class PurchaseOrderOut(StrictOutput):
    id: UUID
    company_id: UUID
    party_id: UUID
    order_number: str | None
    currency: str
    status: str
    notes: str | None
    delivery_note: str | None
    subtotal: Decimal
    tax_total: Decimal
    grand_total: Decimal
    confirmed_at: datetime | None
    received_at: datetime | None
    version: int
    created_at: datetime
    lines: list[PurchaseLineOut] = Field(default_factory=list)

    @field_serializer("subtotal", "tax_total", "grand_total")
    def _ser_tot(self, v: Decimal) -> str:
        return format(v, "f")


class VendorBillCreate(StrictInput):
    company_id: UUID
    party_id: UUID
    vendor_ref: str | None = Field(default=None, max_length=120)
    eqaime_number: str | None = Field(default=None, max_length=64)
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    due_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[PurchaseLineInput] = Field(min_length=1, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str) -> str:
        return normalize_currency(v)


class VendorBillUpdate(StrictInput):
    version: int = Field(ge=1)
    vendor_ref: str | None = Field(default=None, max_length=120)
    eqaime_number: str | None = Field(default=None, max_length=64)
    due_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[PurchaseLineInput] | None = Field(default=None, min_length=1, max_length=200)


class SupplierPaymentCreate(StrictInput):
    payment_date: date
    amount: str
    principal_amount: str | None = None
    vat_deposit_amount: str = "0"
    method: PaymentMethod = "bank_transfer"
    reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("amount")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Payment amount must be positive.")
        return format(dec, "f")

    @field_validator("principal_amount")
    @classmethod
    def _v_principal(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Principal amount cannot be negative.")
        return format(dec, "f")

    @field_validator("vat_deposit_amount")
    @classmethod
    def _v_vat_dep(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("VAT deposit amount cannot be negative.")
        return format(dec, "f")


class SupplierPaymentOut(StrictOutput):
    id: UUID
    company_id: UUID
    bill_id: UUID
    payment_date: date
    amount: Decimal
    principal_amount: Decimal | None = None
    vat_deposit_amount: Decimal = Decimal("0")
    currency: str
    method: str
    reference: str | None
    notes: str | None
    created_at: datetime

    @field_serializer("amount", "vat_deposit_amount")
    def _ser_amt(self, v: Decimal) -> str:
        return format(v, "f")

    @field_serializer("principal_amount")
    def _ser_princ(self, v: Decimal | None) -> str | None:
        return format(v, "f") if v is not None else None


class VendorBillOut(StrictOutput):
    id: UUID
    company_id: UUID
    party_id: UUID
    source_order_id: UUID | None
    bill_number: str | None
    vendor_ref: str | None
    eqaime_number: str | None = None
    currency: str
    status: str
    bill_date: date | None
    due_date: date | None
    notes: str | None
    subtotal: Decimal
    tax_total: Decimal
    grand_total: Decimal
    amount_paid: Decimal
    amount_due: Decimal
    version: int
    created_at: datetime
    lines: list[PurchaseLineOut] = Field(default_factory=list)
    payments: list[SupplierPaymentOut] = Field(default_factory=list)

    @field_serializer("subtotal", "tax_total", "grand_total", "amount_paid", "amount_due")
    def _ser_tot(self, v: Decimal) -> str:
        return format(v, "f")


class VendorAgingRow(StrictOutput):
    party_id: UUID
    currency: str
    current_due: Decimal
    days_1_30: Decimal
    days_31_60: Decimal
    days_61_plus: Decimal
    total_due: Decimal

    @field_serializer("current_due", "days_1_30", "days_31_60", "days_61_plus", "total_due")
    def _ser_bucket(self, v: Decimal) -> str:
        return format(v, "f")
