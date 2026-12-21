"""Strict Pydantic schemas for Expense Advances & Business Trips."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

AdvanceType = Literal["advance", "business_trip"]
ExpenseCategory = Literal["per_diem", "hotel", "transport", "fuel", "meals", "office", "other"]


class ExpenseAdvanceCreate(StrictInput):
    company_id: UUID
    employee_name: str = Field(min_length=1, max_length=200)
    employee_party_id: UUID | None = None
    advance_type: AdvanceType = "advance"
    destination: str | None = Field(default=None, max_length=200)
    is_foreign: bool = False
    trip_days: int = Field(default=0, ge=0, le=365)
    per_diem_rate: str | None = None
    advance_amount: str = "0"
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    issue_date: date
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("advance_amount")
    @classmethod
    def _v_adv(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Advance amount cannot be negative.")
        return format(dec, "f")

    @field_validator("per_diem_rate")
    @classmethod
    def _v_pd(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Per-diem rate cannot be negative.")
        return format(dec, "f")


class ExpenseItemCreate(StrictInput):
    expense_date: date
    category: ExpenseCategory = "other"
    description: str = Field(min_length=1, max_length=300)
    receipt_ref: str | None = Field(default=None, max_length=120)
    eqaime_number: str | None = Field(default=None, max_length=64)
    amount: str
    tax_deductible: bool = True

    @field_validator("amount")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Expense amount must be positive.")
        return format(dec, "f")


class ExpenseItemOut(StrictOutput):
    id: UUID
    advance_id: UUID
    expense_date: date
    category: str
    description: str
    receipt_ref: str | None
    eqaime_number: str | None
    amount: Decimal
    tax_deductible: bool

    @field_serializer("amount")
    def _ser_amt(self, v: Decimal) -> str:
        return format(v, "f")


class ExpenseAdvanceOut(StrictOutput):
    id: UUID
    company_id: UUID
    reference: str
    employee_name: str
    employee_party_id: UUID | None
    advance_type: str
    destination: str | None
    is_foreign: bool
    trip_days: int
    per_diem_rate: Decimal
    advance_amount: Decimal
    spent_amount: Decimal
    balance_due: Decimal
    currency: str
    status: str
    issue_date: date
    notes: str | None
    created_by: UUID
    approved_by: UUID | None
    version: int
    created_at: datetime
    items: list[ExpenseItemOut] = Field(default_factory=list)

    @field_serializer("per_diem_rate", "advance_amount", "spent_amount", "balance_due")
    def _ser_money(self, v: Decimal) -> str:
        return format(v, "f")
