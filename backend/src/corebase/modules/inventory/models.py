"""Inventory SQLAlchemy models (forced RLS, append-only stock ledger, AVCO/FIFO costing)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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


class ProductCategory(Base):
    __tablename__ = "inventory_product_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_inv_prod_cat_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_inv_prod_cat_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Product(Base):
    __tablename__ = "inventory_products"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_inv_products_tenant_id"),
        UniqueConstraint("tenant_id", "sku", name="uq_inv_products_tenant_sku"),
        CheckConstraint(
            "product_type IN ('storable', 'service', 'consumable')",
            name="ck_inv_prod_type",
        ),
        CheckConstraint(
            "valuation_method IN ('avco', 'fifo')",
            name="ck_inv_prod_valuation",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False, default="EA")
    product_type: Mapped[str] = mapped_column(String(16), nullable=False, default="storable")
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    valuation_method: Mapped[str] = mapped_column(String(12), nullable=False, default="avco")
    income_account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    expense_account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    inventory_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Warehouse(Base):
    __tablename__ = "inventory_warehouses"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_inv_warehouses_tenant_id"),
        UniqueConstraint("tenant_id", "company_id", "code", name="uq_inv_wh_company_code"),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_inv_warehouses_company",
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
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StockBalance(Base):
    __tablename__ = "inventory_stock_balances"
    __table_args__ = (
        CheckConstraint("quantity_on_hand >= 0", name="ck_inv_balance_non_negative"),
        ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["inventory_warehouses.tenant_id", "inventory_warehouses.id"],
            name="fk_inv_balance_warehouse",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["inventory_products.tenant_id", "inventory_products.id"],
            name="fk_inv_balance_product",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), primary_key=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    quantity_on_hand: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    reserved_quantity: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    total_value: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    avg_unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    movement_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StockDocument(Base):
    __tablename__ = "inventory_documents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_inv_docs_tenant_id"),
        UniqueConstraint("tenant_id", "company_id", "doc_number", name="uq_inv_docs_number"),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_inv_docs_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reversed_document_id"],
            ["inventory_documents.tenant_id", "inventory_documents.id"],
            name="fk_inv_docs_reversed",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(24), nullable=False)
    doc_number: Mapped[str] = mapped_column(String(48), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reversed_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StockLedgerEntry(Base):
    """Append-only stock ledger (UPDATE/DELETE revoked from corebase_app)."""

    __tablename__ = "inventory_ledger_entries"
    __table_args__ = (
        CheckConstraint("quantity_delta <> 0", name="ck_inv_ledger_nonzero"),
        CheckConstraint("balance_after >= 0", name="ck_inv_ledger_balance_non_neg"),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["inventory_documents.tenant_id", "inventory_documents.id"],
            name="fk_inv_ledger_doc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["inventory_warehouses.tenant_id", "inventory_warehouses.id"],
            name="fk_inv_ledger_warehouse",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["inventory_products.tenant_id", "inventory_products.id"],
            name="fk_inv_ledger_product",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    movement_type: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False, default=Decimal("0"))
    total_cost: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    balance_value_after: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FifoLayer(Base):
    """Per-receipt cost layer for FIFO valuation (consumed oldest-first under row lock)."""

    __tablename__ = "inventory_fifo_layers"
    __table_args__ = (
        CheckConstraint("original_quantity > 0", name="ck_inv_fifo_orig_pos"),
        CheckConstraint("remaining_quantity >= 0", name="ck_inv_fifo_rem_non_neg"),
        CheckConstraint("unit_cost >= 0", name="ck_inv_fifo_cost_non_neg"),
        ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["inventory_warehouses.tenant_id", "inventory_warehouses.id"],
            name="fk_inv_fifo_warehouse",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["inventory_products.tenant_id", "inventory_products.id"],
            name="fk_inv_fifo_product",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_document_id"],
            ["inventory_documents.tenant_id", "inventory_documents.id"],
            name="fk_inv_fifo_doc",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False, default=Decimal("0"))
    original_quantity: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    remaining_quantity: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)


class ReorderPoint(Base):
    __tablename__ = "inventory_reorder_points"
    __table_args__ = (
        CheckConstraint("min_quantity >= 0", name="ck_inv_reorder_non_neg"),
        ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["inventory_warehouses.tenant_id", "inventory_warehouses.id"],
            name="fk_inv_reorder_warehouse",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["inventory_products.tenant_id", "inventory_products.id"],
            name="fk_inv_reorder_product",
            ondelete="CASCADE",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), primary_key=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    min_quantity: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
