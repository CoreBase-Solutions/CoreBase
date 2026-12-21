"""Cashbook SQLAlchemy models (Forced RLS)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from corebase.core.db import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class CashRegister(Base):
    __tablename__ = "cash_registers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_cash_reg_tenant_id"),
        UniqueConstraint("tenant_id", "company_id", "code", name="uq_cash_reg_company_code"),
        CheckConstraint("balance >= 0", name="ck_cash_reg_balance_non_neg"),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_cash_reg_company",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AZN")
    gl_account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    balance: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False, default=Decimal("0"))
    monthly_cash_limit: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("15000")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CashVoucher(Base):
    """Official Cash-In Order (KMO) or Cash-Out Order (KMI)."""

    __tablename__ = "cash_vouchers"
    __table_args__ = (
        CheckConstraint("voucher_type IN ('in', 'out')", name="ck_cash_vouch_type"),
        CheckConstraint("amount > 0", name="ck_cash_vouch_amt_pos"),
        UniqueConstraint("tenant_id", "company_id", "voucher_number", name="uq_cash_vouch_number"),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_cash_vouch_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "register_id"],
            ["cash_registers.tenant_id", "cash_registers.id"],
            name="fk_cash_vouch_register",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    register_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    voucher_type: Mapped[str] = mapped_column(String(8), nullable=False)
    voucher_number: Mapped[str] = mapped_column(String(48), nullable=False)
    voucher_date: Mapped[date] = mapped_column(Date, nullable=False)
    party_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    counterparty_name: Mapped[str] = mapped_column(String(200), nullable=False)
    person_id_doc: Mapped[str | None] = mapped_column(String(120), nullable=True)
    basis: Mapped[str] = mapped_column(String(500), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AZN")
    balance_after: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
