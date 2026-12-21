"""Expense Advances & Business Trips SQLAlchemy models (Forced RLS)."""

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
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from corebase.core.db import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class ExpenseAdvance(Base):
    __tablename__ = "expense_advances"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_exp_adv_tenant_id"),
        UniqueConstraint("tenant_id", "company_id", "reference", name="uq_exp_adv_ref"),
        CheckConstraint("advance_type IN ('advance', 'business_trip')", name="ck_exp_adv_type"),
        CheckConstraint(
            "status IN ('draft', 'submitted', 'approved', 'settled', 'rejected')",
            name="ck_exp_adv_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_exp_adv_company",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reference: Mapped[str] = mapped_column(String(48), nullable=False)
    employee_name: Mapped[str] = mapped_column(String(200), nullable=False)
    employee_party_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    advance_type: Mapped[str] = mapped_column(String(24), nullable=False, default="advance")
    destination: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_foreign: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    trip_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    per_diem_rate: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    advance_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    spent_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    balance_due: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AZN")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExpenseItem(Base):
    __tablename__ = "expense_items"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_exp_item_amt_pos"),
        ForeignKeyConstraint(
            ["tenant_id", "advance_id"],
            ["expense_advances.tenant_id", "expense_advances.id"],
            name="fk_exp_item_adv",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    advance_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    expense_date: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    receipt_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    eqaime_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    tax_deductible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
