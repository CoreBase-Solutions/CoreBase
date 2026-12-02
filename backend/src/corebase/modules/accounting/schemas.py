"""Strict Pydantic schemas for the Accounting Core module."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

AccountType = Literal["asset", "liability", "equity", "revenue", "expense"]
JournalType = Literal["general", "sales", "purchase", "bank", "cash"]


def _non_neg_dec(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec < 0:
        raise ValueError("Amount cannot be negative.")
    return format(dec, "f")


class AccountCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    account_type: AccountType
    currency: str = Field(default="AZN", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)


class AccountOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    name: str
    account_type: str
    currency: str
    is_active: bool
    created_at: datetime


class FiscalPeriodCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=32)
    start_date: date
    end_date: date


class FiscalPeriodOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    start_date: date
    end_date: date
    status: str


class JournalCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=150)
    journal_type: JournalType = "general"


class JournalOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    name: str
    journal_type: str
    is_active: bool


class JournalLineInput(StrictInput):
    account_id: UUID
    description: str = Field(default="", max_length=300)
    debit: str = "0"
    credit: str = "0"

    @field_validator("debit", "credit")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        return _non_neg_dec(v)


class JournalLineOut(StrictOutput):
    id: UUID
    line_no: int
    account_id: UUID
    description: str
    debit: Decimal
    credit: Decimal

    @field_serializer("debit", "credit")
    def _ser_amt(self, v: Decimal) -> str:
        return format(v, "f")


class JournalEntryCreate(StrictInput):
    company_id: UUID
    journal_id: UUID
    entry_date: date
    reference: str | None = Field(default=None, max_length=120)
    memo: str | None = Field(default=None, max_length=1000)
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    lines: list[JournalLineInput] = Field(min_length=2, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)


class JournalReverseRequest(StrictInput):
    reversal_date: date
    memo: str | None = Field(default=None, max_length=500)


class JournalEntryOut(StrictOutput):
    id: UUID
    company_id: UUID
    journal_id: UUID
    entry_number: str | None
    entry_date: date
    reference: str | None
    memo: str | None
    currency: str
    status: str
    total_debit: Decimal
    total_credit: Decimal
    created_by: UUID
    posted_by: UUID | None
    posted_at: datetime | None
    reversed_entry_id: UUID | None
    created_at: datetime
    lines: list[JournalLineOut] = Field(default_factory=list)

    @field_serializer("total_debit", "total_credit")
    def _ser_tot(self, v: Decimal) -> str:
        return format(v, "f")


class TrialBalanceRow(StrictOutput):
    account_id: UUID
    code: str
    name: str
    account_type: str
    total_debit: Decimal
    total_credit: Decimal
    net_balance: Decimal

    @field_serializer("total_debit", "total_credit", "net_balance")
    def _ser_bal(self, v: Decimal) -> str:
        return format(v, "f")


class TrialBalanceOut(StrictOutput):
    company_id: UUID
    as_of: date
    total_debit: Decimal
    total_credit: Decimal
    rows: list[TrialBalanceRow]

    @field_serializer("total_debit", "total_credit")
    def _ser_tot(self, v: Decimal) -> str:
        return format(v, "f")


class AccountActivityRow(StrictOutput):
    entry_id: UUID
    entry_number: str | None
    entry_date: date
    reference: str | None
    description: str
    debit: Decimal
    credit: Decimal

    @field_serializer("debit", "credit")
    def _ser_amt(self, v: Decimal) -> str:
        return format(v, "f")


class StatementLineOut(StrictOutput):
    account_id: UUID
    code: str
    name: str
    balance: Decimal

    @field_serializer("balance")
    def _ser_bal(self, v: Decimal) -> str:
        return format(v, "f")


class IncomeStatementOut(StrictOutput):
    date_from: date
    date_to: date
    revenues: list[StatementLineOut]
    expenses: list[StatementLineOut]
    total_revenue: Decimal
    total_expense: Decimal
    net_income: Decimal

    @field_serializer("total_revenue", "total_expense", "net_income")
    def _ser_tot(self, v: Decimal) -> str:
        return format(v, "f")


class BalanceSheetOut(StrictOutput):
    as_of: date
    assets: list[StatementLineOut]
    liabilities: list[StatementLineOut]
    equity: list[StatementLineOut]
    total_assets: Decimal
    total_liabilities: Decimal
    total_equity: Decimal
    current_earnings: Decimal
    total_liabilities_and_equity: Decimal
    is_balanced: bool

    @field_serializer(
        "total_assets",
        "total_liabilities",
        "total_equity",
        "current_earnings",
        "total_liabilities_and_equity",
    )
    def _ser_tot(self, v: Decimal) -> str:
        return format(v, "f")


class FinancialStatementsOut(StrictOutput):
    company_id: UUID
    currency: str
    income_statement: IncomeStatementOut
    balance_sheet: BalanceSheetOut
