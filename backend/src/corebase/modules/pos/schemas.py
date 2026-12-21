"""Strict Pydantic schemas for POS Shifts & Fiscal Receipts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

EkassaDriverName = Literal["mock_nka", "omnitech", "azsmart", "nba", "sunmi"]
ReceiptType = Literal["sale", "refund"]


class PosShiftOpenIn(StrictInput):
    company_id: UUID
    terminal_code: str = Field(default="POS-01", min_length=1, max_length=32)
    ekassa_driver: EkassaDriverName = "mock_nka"
    opening_cash: str = "0"

    @field_validator("opening_cash")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Opening cash cannot be negative.")
        return format(dec, "f")


class PosShiftCloseIn(StrictInput):
    closing_cash: str

    @field_validator("closing_cash")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Closing cash cannot be negative.")
        return format(dec, "f")


class PosShiftOut(StrictOutput):
    id: UUID
    company_id: UUID
    shift_number: str
    terminal_code: str
    ekassa_driver: str
    opened_by: UUID
    opened_at: datetime
    closed_at: datetime | None
    opening_cash: Decimal
    closing_cash: Decimal | None
    total_cash_sales: Decimal
    total_card_sales: Decimal
    total_refunds: Decimal
    status: str

    @field_serializer("opening_cash", "total_cash_sales", "total_card_sales", "total_refunds")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")

    @field_serializer("closing_cash")
    def _ser_opt(self, v: Decimal | None) -> str | None:
        return format(v, "f") if v is not None else None


class PosReceiptItemIn(StrictInput):
    name: str = Field(min_length=1, max_length=200)
    barcode: str | None = Field(default=None, max_length=64)
    quantity: str = "1"
    unit_price: str
    vat_rate: str = "18"


class PosReceiptCreateIn(StrictInput):
    shift_id: UUID
    receipt_type: ReceiptType = "sale"
    cash_amount: str = "0"
    card_amount: str = "0"
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    items: list[PosReceiptItemIn] = Field(min_length=1, max_length=100)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("cash_amount", "card_amount")
    @classmethod
    def _v_non_neg(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Payment amount cannot be negative.")
        return format(dec, "f")


class PosReceiptOut(StrictOutput):
    id: UUID
    company_id: UUID
    shift_id: UUID
    receipt_number: str
    receipt_type: str
    cash_amount: Decimal
    card_amount: Decimal
    total_amount: Decimal
    vat_amount: Decimal
    currency: str
    fiscal_document_id: str | None
    fiscal_qr_url: str | None
    items_json: list[dict[str, Any]]
    created_at: datetime

    @field_serializer("cash_amount", "card_amount", "total_amount", "vat_amount")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")
