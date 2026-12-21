"""Strict Pydantic schemas for Persisted Bank-Client."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

BankFormat = Literal["generic", "kapital", "pasha", "abb", "access", "respublika"]


class BankAccountCreate(StrictInput):
    company_id: UUID
    bank_name: str = Field(min_length=1, max_length=150)
    iban: str = Field(min_length=8, max_length=64)
    swift: str | None = Field(default=None, max_length=32)
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    gl_account_id: UUID | None = None
    opening_balance: str = "0"

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("opening_balance")
    @classmethod
    def _v_bal(cls, v: str) -> str:
        return format(parse_exact_decimal(v), "f")


class BankAccountOut(StrictOutput):
    id: UUID
    company_id: UUID
    bank_name: str
    iban: str
    swift: str | None
    currency: str
    gl_account_id: UUID | None
    current_balance: Decimal
    is_active: bool
    created_at: datetime

    @field_serializer("current_balance")
    def _ser_bal(self, v: Decimal) -> str:
        return format(v, "f")


class BankTransactionOut(StrictOutput):
    id: UUID
    company_id: UUID
    bank_account_id: UUID
    statement_id: UUID | None
    tx_date: date
    direction: str
    amount: Decimal
    currency: str
    counterparty: str
    reference: str
    status: str
    reconciled_invoice_id: UUID | None
    reconciled_bill_id: UUID | None
    reconciled_at: datetime | None
    created_at: datetime

    @field_serializer("amount")
    def _ser_amt(self, v: Decimal) -> str:
        return format(v, "f")


class BankStatementImportOut(StrictOutput):
    statement_id: UUID
    bank_account_id: UUID
    bank_format: str
    filename: str
    imported_count: int
    duplicate_skipped_count: int
    current_balance: Decimal

    @field_serializer("current_balance")
    def _ser_bal(self, v: Decimal) -> str:
        return format(v, "f")
