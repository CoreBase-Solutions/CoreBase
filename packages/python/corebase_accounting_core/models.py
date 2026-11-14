"""SQLAlchemy ORM models for Phase 8.1 Accounting Core (ADR-0020, INV-ACC-01..12).

Every table is tenant-owned and enforced by composite foreign keys (id, tenant_id).
RLS is forced on all tables.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import (
    text as sa_text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from corebase_core import Base

TZDateTime = DateTime(timezone=True)


class AccountingFiscalYear(Base):
    """A fiscal year defined for a specific company within a tenant."""

    __tablename__ = "accounting_fiscal_years"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_accounting_fiscal_years_id_tenant"),
        UniqueConstraint(
            "company_id",
            "tenant_id",
            "start_date",
            "end_date",
            name="uq_accounting_fiscal_years_company_dates",
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_accounting_fiscal_years_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["closed_by_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_accounting_fiscal_years_closed_by",
            ondelete="RESTRICT",
        ),
        CheckConstraint("start_date < end_date", name="ck_accounting_fiscal_years_dates"),
        Index(
            "ix_accounting_fiscal_years_company",
            "tenant_id",
            "company_id",
            "start_date",
            "end_date",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    year_name: Mapped[str] = mapped_column(String(64), nullable=False)
    start_date: Mapped[date] = mapped_column(Date(), nullable=False)
    end_date: Mapped[date] = mapped_column(Date(), nullable=False)
    is_closed: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    closed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    closed_by_user_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )

    periods: Mapped[list["AccountingFiscalPeriod"]] = relationship(
        "AccountingFiscalPeriod",
        back_populates="fiscal_year",
        cascade="all, delete-orphan",
        primaryjoin=(
            "and_(AccountingFiscalYear.id == foreign(AccountingFiscalPeriod.fiscal_year_id), "
            "AccountingFiscalYear.tenant_id == foreign(AccountingFiscalPeriod.tenant_id))"
        ),
    )


class AccountingFiscalPeriod(Base):
    """An accounting period (e.g. monthly/quarterly) within a fiscal year."""

    __tablename__ = "accounting_fiscal_periods"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_accounting_fiscal_periods_id_tenant"),
        UniqueConstraint(
            "fiscal_year_id",
            "tenant_id",
            "period_number",
            name="uq_accounting_fiscal_periods_year_num",
        ),
        ForeignKeyConstraint(
            ["fiscal_year_id", "tenant_id"],
            ["accounting_fiscal_years.id", "accounting_fiscal_years.tenant_id"],
            name="fk_accounting_fiscal_periods_year",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_accounting_fiscal_periods_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["locked_by_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_accounting_fiscal_periods_locked_by",
            ondelete="RESTRICT",
        ),
        CheckConstraint("start_date <= end_date", name="ck_accounting_fiscal_periods_dates"),
        CheckConstraint(
            "status IN ('OPEN', 'SOFT_LOCKED', 'HARD_LOCKED')",
            name="ck_accounting_fiscal_periods_status",
        ),
        Index(
            "ix_accounting_fiscal_periods_lookup",
            "tenant_id",
            "company_id",
            "start_date",
            "end_date",
            "status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    fiscal_year_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    period_number: Mapped[int] = mapped_column(Integer(), nullable=False)
    period_name: Mapped[str] = mapped_column(String(64), nullable=False)
    start_date: Mapped[date] = mapped_column(Date(), nullable=False)
    end_date: Mapped[date] = mapped_column(Date(), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    locked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    locked_by_user_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )

    fiscal_year: Mapped[AccountingFiscalYear] = relationship(
        "AccountingFiscalYear",
        back_populates="periods",
        primaryjoin=(
            "and_(AccountingFiscalYear.id == foreign(AccountingFiscalPeriod.fiscal_year_id), "
            "AccountingFiscalYear.tenant_id == foreign(AccountingFiscalPeriod.tenant_id))"
        ),
    )


class AccountingAccount(Base):
    """An account in the Chart of Accounts, company-owned with hierarchical parent."""

    __tablename__ = "accounting_accounts"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_accounting_accounts_id_tenant"),
        UniqueConstraint(
            "company_id", "tenant_id", "account_code", name="uq_accounting_accounts_company_code"
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_accounting_accounts_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["parent_account_id", "tenant_id"],
            ["accounting_accounts.id", "accounting_accounts.tenant_id"],
            name="fk_accounting_accounts_parent",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "normal_balance IN ('DEBIT', 'CREDIT')", name="ck_accounting_accounts_normal_balance"
        ),
        CheckConstraint(
            "account_type IN ('ASSET', 'LIABILITY', 'EQUITY', 'REVENUE', 'EXPENSE')",
            name="ck_accounting_accounts_type",
        ),
        CheckConstraint("account_class BETWEEN 1 AND 9", name="ck_accounting_accounts_class"),
        Index(
            "ix_accounting_accounts_lookup", "tenant_id", "company_id", "account_code", "is_active"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    account_class: Mapped[int] = mapped_column(Integer(), nullable=False)
    account_type: Mapped[str] = mapped_column(String(64), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(16), nullable=False)
    parent_account_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AZN")
    is_reconciliation: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    allow_posting: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )

    parent_account: Mapped["AccountingAccount | None"] = relationship(
        "AccountingAccount",
        remote_side=[id, tenant_id],
        primaryjoin="and_(AccountingAccount.id == foreign(AccountingAccount.parent_account_id), "
        "AccountingAccount.tenant_id == foreign(AccountingAccount.tenant_id))",
    )


class AccountingJournal(Base):
    """An accounting journal (General, Sales, Purchase, Bank, Cash, etc.)."""

    __tablename__ = "accounting_journals"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_accounting_journals_id_tenant"),
        UniqueConstraint(
            "company_id", "tenant_id", "journal_code", name="uq_accounting_journals_company_code"
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_accounting_journals_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["default_debit_account_id", "tenant_id"],
            ["accounting_accounts.id", "accounting_accounts.tenant_id"],
            name="fk_accounting_journals_def_debit",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["default_credit_account_id", "tenant_id"],
            ["accounting_accounts.id", "accounting_accounts.tenant_id"],
            name="fk_accounting_journals_def_credit",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "journal_type IN ("
            "'GENERAL', 'SALES', 'PURCHASE', 'BANK', 'CASH', 'PAYROLL', 'ADJUSTMENT'"
            ")",
            name="ck_accounting_journals_type",
        ),
        Index(
            "ix_accounting_journals_lookup", "tenant_id", "company_id", "journal_code", "is_active"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    journal_code: Mapped[str] = mapped_column(String(16), nullable=False)
    journal_name: Mapped[str] = mapped_column(String(128), nullable=False)
    journal_type: Mapped[str] = mapped_column(String(32), nullable=False)
    default_debit_account_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    default_credit_account_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )


class AccountingEntry(Base):
    """A double-entry general ledger entry (header).

    Transitions: DRAFT -> PENDING_APPROVAL -> POSTED -> REVERSED.
    Once POSTED, entry and lines are immutable per database trigger.
    """

    __tablename__ = "accounting_entries"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_accounting_entries_id_tenant"),
        UniqueConstraint(
            "company_id", "tenant_id", "entry_number", name="uq_accounting_entries_company_num"
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_accounting_entries_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["journal_id", "tenant_id"],
            ["accounting_journals.id", "accounting_journals.tenant_id"],
            name="fk_accounting_entries_journal",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["period_id", "tenant_id"],
            ["accounting_fiscal_periods.id", "accounting_fiscal_periods.tenant_id"],
            name="fk_accounting_entries_period",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["reversal_of_entry_id", "tenant_id"],
            ["accounting_entries.id", "accounting_entries.tenant_id"],
            name="fk_accounting_entries_reversal",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_accounting_entries_creator",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["approved_by_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_accounting_entries_approver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["posted_by_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_accounting_entries_poster",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'PENDING_APPROVAL', 'POSTED', 'REVERSED')",
            name="ck_accounting_entries_status",
        ),
        Index("ix_accounting_entries_lookup", "tenant_id", "company_id", "entry_date", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    journal_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    period_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    entry_number: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date(), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")
    source_document_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_document_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    reversal_of_entry_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    memo: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    approved_by_user_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    posted_by_user_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )

    journal: Mapped[AccountingJournal] = relationship(
        "AccountingJournal",
        primaryjoin="and_(AccountingJournal.id == foreign(AccountingEntry.journal_id), "
        "AccountingJournal.tenant_id == foreign(AccountingEntry.tenant_id))",
    )
    period: Mapped[AccountingFiscalPeriod] = relationship(
        "AccountingFiscalPeriod",
        overlaps="journal",
        primaryjoin="and_(AccountingFiscalPeriod.id == foreign(AccountingEntry.period_id), "
        "AccountingFiscalPeriod.tenant_id == foreign(AccountingEntry.tenant_id))",
    )
    lines: Mapped[list["AccountingEntryLine"]] = relationship(
        "AccountingEntryLine",
        back_populates="entry",
        cascade="all, delete-orphan",
        order_by="AccountingEntryLine.line_number",
        primaryjoin="and_(AccountingEntry.id == foreign(AccountingEntryLine.entry_id), "
        "AccountingEntry.tenant_id == foreign(AccountingEntryLine.tenant_id))",
    )


class AccountingEntryLine(Base):
    """An individual balanced debit or credit line within a journal entry."""

    __tablename__ = "accounting_entry_lines"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_accounting_entry_lines_id_tenant"),
        UniqueConstraint(
            "entry_id", "tenant_id", "line_number", name="uq_accounting_entry_lines_entry_line"
        ),
        ForeignKeyConstraint(
            ["entry_id", "tenant_id"],
            ["accounting_entries.id", "accounting_entries.tenant_id"],
            name="fk_accounting_entry_lines_entry",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["account_id", "tenant_id"],
            ["accounting_accounts.id", "accounting_accounts.tenant_id"],
            name="fk_accounting_entry_lines_account",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_accounting_entry_lines_party",
            ondelete="RESTRICT",
        ),
        CheckConstraint("amount_currency > 0", name="ck_accounting_entry_lines_amount_positive"),
        CheckConstraint("fx_rate > 0", name="ck_accounting_entry_lines_fx_rate_positive"),
        CheckConstraint(
            "debit_amount >= 0 AND credit_amount >= 0",
            name="ck_accounting_entry_lines_amounts_nonneg",
        ),
        CheckConstraint(
            "((debit_amount > 0 AND credit_amount = 0) OR "
            "(credit_amount > 0 AND debit_amount = 0))",
            name="ck_accounting_entry_lines_one_sided",
        ),
        Index("ix_accounting_entry_lines_account", "tenant_id", "account_id", "created_at"),
        Index("ix_accounting_entry_lines_party", "tenant_id", "party_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    entry_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    account_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    party_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    line_number: Mapped[int] = mapped_column(Integer(), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount_currency: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    fx_rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 8), nullable=False, default=Decimal("1.00000000")
    )
    debit_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0.000000")
    )
    credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0.000000")
    )
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    project_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    branch_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )

    entry: Mapped[AccountingEntry] = relationship(
        "AccountingEntry",
        back_populates="lines",
        primaryjoin="and_(AccountingEntry.id == foreign(AccountingEntryLine.entry_id), "
        "AccountingEntry.tenant_id == foreign(AccountingEntryLine.tenant_id))",
    )
    account: Mapped[AccountingAccount] = relationship(
        "AccountingAccount",
        overlaps="entry,lines",
        primaryjoin="and_(AccountingAccount.id == foreign(AccountingEntryLine.account_id), "
        "AccountingAccount.tenant_id == foreign(AccountingEntryLine.tenant_id))",
    )


class AccountingIdempotencyRecord(Base):
    """Guarantees idempotency of mutating accounting operations."""

    __tablename__ = "accounting_idempotency_records"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_accounting_idempotency_records_id_tenant"),
        UniqueConstraint(
            "tenant_id", "user_id", "idempotency_key", name="uq_accounting_idempotency_user_key"
        ),
        ForeignKeyConstraint(
            ["user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_accounting_idempotency_user",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["entry_id", "tenant_id"],
            ["accounting_entries.id", "accounting_entries.tenant_id"],
            name="fk_accounting_idempotency_entry",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint(
            "length(trim(idempotency_key)) > 0", name="ck_accounting_idempotency_key_nonempty"
        ),
        CheckConstraint(
            "request_hash ~ '^[0-9a-f]{64}$'", name="ck_accounting_idempotency_hash_format"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
