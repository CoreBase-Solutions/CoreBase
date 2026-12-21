"""Strict Pydantic schemas for the Cashbook module."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

VoucherType = Literal["in", "out"]


class CashRegisterCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    gl_account_id: UUID | None = None
    monthly_cash_limit: str = "15000"

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("monthly_cash_limit")
    @classmethod
    def _v_lim(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Limit cannot be negative.")
        return format(dec, "f")


class CashRegisterOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    name: str
    currency: str
    gl_account_id: UUID | None
    balance: Decimal
    monthly_cash_limit: Decimal
    is_active: bool
    created_at: datetime

    @field_serializer("balance", "monthly_cash_limit")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class CashVoucherCreate(StrictInput):
    register_id: UUID
    voucher_type: VoucherType
    voucher_date: date
    party_id: UUID | None = None
    counterparty_name: str = Field(min_length=1, max_length=200)
    person_id_doc: str | None = Field(default=None, max_length=120)
    basis: str = Field(min_length=1, max_length=500)
    amount: str

    @field_validator("amount")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Voucher amount must be positive.")
        return format(dec, "f")


class CashVoucherOut(StrictOutput):
    id: UUID
    company_id: UUID
    register_id: UUID
    voucher_type: str
    voucher_number: str
    voucher_date: date
    party_id: UUID | None
    counterparty_name: str
    person_id_doc: str | None
    basis: str
    amount: Decimal
    currency: str
    balance_after: Decimal
    monthly_cash_out_total: Decimal = Decimal("0")
    cash_limit_warning: bool = False
    created_at: datetime

    @field_serializer("amount", "balance_after", "monthly_cash_out_total")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")
