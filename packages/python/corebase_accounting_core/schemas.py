"""Pydantic v2 schemas for Accounting Core contracts (INV-15, extra='forbid')."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


# ==============================================================================
# Accounts
# ==============================================================================


class AccountBalanceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    account_code: str
    account_name: str
    debit: Decimal
    credit: Decimal
    balance: Decimal


class AccountActivityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    entry_id: UUID
    entry_number: str
    entry_date: date
    status: str
    reversal_of_entry_id: UUID | None
    debit: Decimal
    credit: Decimal


class AccountCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    company_id: UUID
    account_code: str = Field(min_length=1, max_length=32)
    account_name: str = Field(min_length=1, max_length=255)
    account_class: int = Field(ge=1, le=9)
    account_type: Literal["ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"]
    normal_balance: Literal["DEBIT", "CREDIT"]
    parent_account_id: UUID | None = None
    currency: CurrencyCode = "AZN"
    is_reconciliation: bool = False
    allow_posting: bool = True


class AccountUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    account_name: str | None = Field(default=None, min_length=1, max_length=255)
    is_active: bool | None = None
    allow_posting: bool | None = None
    parent_account_id: UUID | None = None


class AccountResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    tenant_id: UUID
    company_id: UUID
    account_code: str
    account_name: str
    account_class: int
    account_type: str
    normal_balance: str
    parent_account_id: UUID | None
    currency: str
    is_reconciliation: bool
    is_active: bool
    allow_posting: bool
    created_at: datetime
    updated_at: datetime


# ==============================================================================
# Fiscal Years & Periods
# ==============================================================================


class FiscalYearCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    company_id: UUID
    year_name: str = Field(min_length=1, max_length=64)
    start_date: date
    end_date: date


class FiscalYearResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    tenant_id: UUID
    company_id: UUID
    year_name: str
    start_date: date
    end_date: date
    is_closed: bool
    closed_at: datetime | None
    closed_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class FiscalPeriodCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    company_id: UUID
    fiscal_year_id: UUID
    period_number: int = Field(ge=1)
    period_name: str = Field(min_length=1, max_length=64)
    start_date: date
    end_date: date


class FiscalPeriodLockBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["SOFT_LOCKED", "HARD_LOCKED", "OPEN"]


class FiscalPeriodResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    tenant_id: UUID
    company_id: UUID
    fiscal_year_id: UUID
    period_number: int
    period_name: str
    start_date: date
    end_date: date
    status: str
    locked_at: datetime | None
    locked_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


# ==============================================================================
# Journals
# ==============================================================================


class JournalCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    company_id: UUID
    journal_code: str = Field(min_length=1, max_length=16)
    journal_name: str = Field(min_length=1, max_length=128)
    journal_type: Literal["GENERAL", "SALES", "PURCHASE", "BANK", "CASH", "PAYROLL", "ADJUSTMENT"]
    default_debit_account_id: UUID | None = None
    default_credit_account_id: UUID | None = None


class JournalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    tenant_id: UUID
    company_id: UUID
    journal_code: str
    journal_name: str
    journal_type: str
    default_debit_account_id: UUID | None
    default_credit_account_id: UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ==============================================================================
# Entries & Lines
# ==============================================================================


class JournalLineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    account_id: UUID
    party_id: UUID | None = None
    line_number: int = Field(ge=1)
    currency: CurrencyCode
    amount_currency: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    fx_rate: Decimal = Field(default=Decimal("1.00000000"), gt=0, max_digits=18, decimal_places=8)
    debit_amount: Decimal = Field(
        default=Decimal("0.000000"), ge=0, max_digits=20, decimal_places=6
    )
    credit_amount: Decimal = Field(
        default=Decimal("0.000000"), ge=0, max_digits=20, decimal_places=6
    )
    cost_center: str | None = Field(default=None, max_length=64)
    project_code: str | None = Field(default=None, max_length=64)
    branch_id: UUID | None = None
    description: str | None = Field(default=None, max_length=500)


class JournalLineResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    entry_id: UUID
    account_id: UUID
    party_id: UUID | None
    line_number: int
    currency: str
    amount_currency: Decimal
    fx_rate: Decimal
    debit_amount: Decimal
    credit_amount: Decimal
    cost_center: str | None
    project_code: str | None
    branch_id: UUID | None
    description: str | None


class JournalEntryCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    company_id: UUID
    journal_id: UUID
    period_id: UUID
    entry_date: date
    memo: str | None = Field(default=None, max_length=1000)
    source_document_type: str | None = Field(default=None, max_length=64)
    source_document_id: UUID | None = None
    lines: list[JournalLineCreate] = Field(min_length=2, max_length=200)


class JournalEntryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    tenant_id: UUID
    company_id: UUID
    journal_id: UUID
    period_id: UUID
    entry_number: str
    entry_date: date
    status: Literal["DRAFT", "PENDING_APPROVAL", "POSTED", "REVERSED"]
    total_debit: Decimal
    total_credit: Decimal
    memo: str | None
    source_document_type: str | None
    source_document_id: UUID | None
    reversal_of_entry_id: UUID | None
    reversal_reason: str | None
    created_by_user_id: UUID
    approved_by_user_id: UUID | None
    posted_at: datetime | None
    posted_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime
    lines: list[JournalLineResponse] = []


class JournalEntryReverseBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reason: str = Field(min_length=3, max_length=500)
    accounting_date: date | None = None
