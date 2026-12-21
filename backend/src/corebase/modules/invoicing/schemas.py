"""Strict Pydantic schemas for Invoicing & Payments."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

PaymentMethod = Literal["bank_transfer", "cash", "card", "other"]


class InvoiceLineInput(StrictInput):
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


class InvoiceLineOut(StrictOutput):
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


class InvoiceCreate(StrictInput):
    company_id: UUID
    party_id: UUID
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    due_date: date | None = None
    source_ref: str | None = Field(default=None, max_length=120)
    eqaime_number: str | None = Field(default=None, max_length=64)
    contract_number: str | None = Field(default=None, max_length=64)
    contract_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[InvoiceLineInput] = Field(min_length=1, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str) -> str:
        return normalize_currency(v)


class InvoiceUpdate(StrictInput):
    version: int = Field(ge=1)
    due_date: date | None = None
    eqaime_number: str | None = Field(default=None, max_length=64)
    contract_number: str | None = Field(default=None, max_length=64)
    contract_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[InvoiceLineInput] | None = Field(default=None, min_length=1, max_length=200)


class InvoiceFiscalRefUpdate(StrictInput):
    version: int | None = Field(default=None, ge=1)
    eqaime_number: str | None = Field(default=None, max_length=64)
    contract_number: str | None = Field(default=None, max_length=64)
    contract_date: date | None = None


class CreditNoteCreate(StrictInput):
    amount: str | None = None
    reason: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("amount")
    @classmethod
    def _v_cn_amount(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Credit note amount must be positive.")
        return format(dec, "f")


class PaymentCreate(StrictInput):
    payment_date: date
    amount: str
    method: PaymentMethod = "bank_transfer"
    reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("amount")
    @classmethod
    def _v_amount(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Payment amount must be positive.")
        return format(dec, "f")


class PaymentOut(StrictOutput):
    id: UUID
    company_id: UUID
    invoice_id: UUID
    payment_date: date
    amount: Decimal
    currency: str
    method: str
    reference: str | None
    notes: str | None
    created_at: datetime

    @field_serializer("amount")
    def _ser_amount(self, v: Decimal) -> str:
        return format(v, "f")


class InvoiceOut(StrictOutput):
    id: UUID
    company_id: UUID
    party_id: UUID
    doc_type: str
    credited_invoice_id: UUID | None
    source_ref: str | None
    invoice_number: str | None
    currency: str
    status: str
    issue_date: date | None
    due_date: date | None
    eqaime_number: str | None
    eqaime_status: str = "draft"
    contract_number: str | None
    contract_date: date | None
    notes: str | None
    subtotal: Decimal
    tax_total: Decimal
    grand_total: Decimal
    amount_paid: Decimal
    amount_due: Decimal
    version: int
    created_at: datetime
    lines: list[InvoiceLineOut] = Field(default_factory=list)
    payments: list[PaymentOut] = Field(default_factory=list)

    @field_serializer("subtotal", "tax_total", "grand_total", "amount_paid", "amount_due")
    def _ser_totals(self, v: Decimal) -> str:
        return format(v, "f")


class CurrencyAgingSummary(StrictOutput):
    currency: str
    open_count: int
    overdue_count: int
    total_due: Decimal
    overdue_due: Decimal

    @field_serializer("total_due", "overdue_due")
    def _ser_due(self, v: Decimal) -> str:
        return format(v, "f")


class PaymentLedgerRow(StrictOutput):
    id: UUID
    invoice_id: UUID
    invoice_number: str | None
    party_id: UUID
    payment_date: date
    amount: Decimal
    currency: str
    method: str
    reference: str | None
    created_at: datetime

    @field_serializer("amount")
    def _ser_amt(self, v: Decimal) -> str:
        return format(v, "f")


class CustomerAgingRow(StrictOutput):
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
