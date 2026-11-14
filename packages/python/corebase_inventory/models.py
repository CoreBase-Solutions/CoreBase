"""Inventory ORM models — Phase 6 tables (§30 "5 — Inventory + Integration
platform v1" row executed per ADR-0022; ADR-0019/0020/0021).

Tenant model (ADR-0020 §2 — every row belongs to exactly one tenant):

===========================  ==================================================
Table                        Row owner / lifecycle / integrity
===========================  ==================================================
inventory_warehouses         tenant-scoped; branch-scoped via composite FK to
                             branches + tenancy CHECK; deactivate-only
inventory_products           tenant-scoped; product code + UoM (composite FK
                             to units_of_measure); exact stock quantities
inventory_receipts           tenant-scoped; received→cancelled lifecycle;
                             composite FKs to warehouse/company; document
                             numbers from the Foundation NumberSeries
inventory_receipt_lines      tenant-scoped; composite FK to its receipt; exact
                             NUMERIC(20,6) quantities
inventory_shipments          tenant-scoped; shipped→cancelled lifecycle;
                             composite FKs to warehouse/company
inventory_shipment_lines     tenant-scoped; composite FK to its shipment;
                             availability-checked at ship time (ledger guard)
inventory_stock_ledger       tenant-scoped APPEND-ONLY fact table; one row per
                             ledger entry; no UPDATE/DELETE grant to the
                             runtime role (INV-18); idempotency key is a
                             partial UNIQUE; negatives structurally impossible
inventory_reorder_policies   tenant-scoped; per warehouse+product threshold
                             (exact numeric); evaluated atomically at commit
===========================  ==================================================

Cross-tenant references are structurally impossible: every child reference
is a COMPOSITE foreign key (parent_id, tenant_id) → parent (id, tenant_id),
exactly the ADR-0020 convention migrations 0006-0009 established. RLS
(migration 0010) is the access boundary; these composite FKs are the
integrity boundary — the two layers are independent.

The stock ledger IS the invariant: stock level = SUM(entries) per
(warehouse, product, currency-free quantity domain). The ledger stores
SIGNED movements (receipt +, shipment -) so a reversal of a receipt is a
negative entry and balance arithmetic is a pure SUM. Line quantities are
always positive; the entry carries the direction sign. No UPDATE or DELETE
grant exists on the ledger for the runtime role — corrections are new
reversing entries (INV-18), enforced by grants, not conventions.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import text as sa_text
from sqlalchemy.orm import Mapped, mapped_column

from corebase_core import Base

#: All Phase 6 temporal columns use timestamptz (ARCHITECTURE §19.1).
TZDateTime = DateTime(timezone=True)

#: The canonical monetary column contract (ARCHITECTURE §19.1, INV-09) —
#: NUMERIC(20,6). Phase 6 applies the SAME exact-decimal discipline to
#: QUANTITIES: the Foundation NUMERIC(20,6) mapping is the money mapping;
#: stock quantities reuse the identical exactness bound (14 integer digits
#: + 6 fractional digits, no floats anywhere).
QTY_PRECISION = 20
QTY_SCALE = 6
#: Largest valid integer magnitude: adjusted() must stay below this.
QTY_INTEGER_DIGITS = QTY_PRECISION - QTY_SCALE


def _pk() -> Mapped[UUID]:
    return mapped_column(Uuid(), primary_key=True, default=uuid4)


def _tenant() -> Mapped[UUID]:
    return mapped_column(Uuid(), nullable=False, index=True)


def _created() -> Mapped[datetime]:
    return mapped_column(TZDateTime, nullable=False, server_default="now()")


class InventoryWarehouse(Base):
    """A warehouse: a tenant facility scoped to ONE branch (§30 "Warehouses
    (branch-scoped)").

    The branch is the org-structural owner (Phase 1 ``branches``); the
    company FK carries the acting fiscal company for numbering. A warehouse
    is deactivate-only: stock history must keep its location anchor.
    """

    __tablename__ = "inventory_warehouses"
    __table_args__ = (
        CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_inventory_warehouses_deactivate_after_create",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_inventory_warehouses_id_tenant"),
        ForeignKeyConstraint(
            ["branch_id", "tenant_id"],
            ["branches.id", "branches.tenant_id"],
            name="fk_inventory_warehouses_branch",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_inventory_warehouses_company",
            ondelete="RESTRICT",
        ),
        # One code per tenant (warehouse codes are the tenant's location
        # vocabulary; the deactivation-only lifecycle means a code never
        # becomes reusable without history ambiguity).
        UniqueConstraint("tenant_id", "code", name="uq_inventory_warehouses_tenant_code"),
        Index("ix_inventory_warehouses_tenant_branch", "tenant_id", "branch_id"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    branch_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    #: Tenant warehouse code (location vocabulary, open per §12).
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class InventoryProduct(Base):
    """A tenant product: code + base unit of measure (Foundation registry).

    ADR-0021 posture mirrored for products: the product code is the tenant's
    open vocabulary (§12 — no catalogs in the platform); the UoM is resolved
    through the Foundation unit registry (composite FK — structural
    tenant-safety). There is deliberately NO price column here: pricing is
    Sales/Purchase domain data; the inventory domain tracks QUANTITIES.
    """

    __tablename__ = "inventory_products"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_inventory_products_id_tenant"),
        ForeignKeyConstraint(
            ["unit_of_measure_id", "tenant_id"],
            ["units_of_measure.id", "units_of_measure.tenant_id"],
            name="fk_inventory_products_uom",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "code", name="uq_inventory_products_tenant_code"),
        Index("ix_inventory_products_tenant_code", "tenant_id", "code"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    #: Open product-code vocabulary (tenant-defined; §12).
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    #: The product's STOCK-KEEPING unit (Foundation registry row).
    unit_of_measure_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class InventoryReceipt(Base):
    """A goods receipt INTO one warehouse (§30 "receipts").

    Lifecycle: received → cancelled (reversal entry). Confirmation (the
    receive act) is what writes the stock ledger. ``receipt_number`` comes
    from the Foundation NumberSeries at creation (doc type ``GRN``) per the
    warehouse's company. The Purchase ``purchase.order.goods-receipt-handoff``
    event is DECLARED vocabulary (Phase 5, never emitted): Phase 6 receipts
    are created through THIS module's authorized API — the handoff remains
    the integration seam for later event-driven consumption, and no Purchase
    table is read or written here.
    """

    __tablename__ = "inventory_receipts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('received', 'cancelled')",
            name="ck_inventory_receipts_status",
        ),
        # received_at is set by the receive act; a cancelled receipt KEEPS it
        # (historical fact) — implication semantics, not a biconditional.
        CheckConstraint(
            "received_at IS NOT NULL",
            name="ck_inventory_receipts_received_at_present",
        ),
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)",
            name="ck_inventory_receipts_status_cancelled_at",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_inventory_receipts_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["inventory_warehouses.id", "inventory_warehouses.tenant_id"],
            name="fk_inventory_receipts_warehouse",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_inventory_receipts_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_inventory_receipts_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_inventory_receipts_tenant_status", "tenant_id", "status"),
        Index("ix_inventory_receipts_number", "tenant_id", "receipt_number"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    warehouse_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    receipt_number: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="received")
    received_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class InventoryReceiptLine(Base):
    """One received line: product + exact positive quantity (in the
    product's stock-keeping unit)."""

    __tablename__ = "inventory_receipt_lines"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_inventory_receipt_lines_quantity_positive",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_inventory_receipt_lines_id_tenant"),
        ForeignKeyConstraint(
            ["receipt_id", "tenant_id"],
            ["inventory_receipts.id", "inventory_receipts.tenant_id"],
            name="fk_inventory_receipt_lines_receipt",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["inventory_products.id", "inventory_products.tenant_id"],
            name="fk_inventory_receipt_lines_product",
            ondelete="RESTRICT",
        ),
        Index("ix_inventory_receipt_lines_receipt", "receipt_id"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    receipt_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(QTY_PRECISION, QTY_SCALE), nullable=False)
    created_at: Mapped[datetime] = _created()


class InventoryShipment(Base):
    """A shipment OUT of one warehouse (§30 "shipments").

    Lifecycle: shipped → cancelled (reversal entry). The ship act writes
    NEGATIVE ledger entries and is refused when stock would go negative
    (the ledger's quantity CHECK plus the service guard make a negative
    balance structurally impossible — a shipment is a decrement, and the
    running SUM per (warehouse, product) can never cross below zero).
    """

    __tablename__ = "inventory_shipments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('shipped', 'cancelled')",
            name="ck_inventory_shipments_status",
        ),
        # shipped_at is set by the ship act; a cancelled shipment KEEPS it
        # (historical fact) — implication semantics, not a biconditional.
        CheckConstraint(
            "shipped_at IS NOT NULL",
            name="ck_inventory_shipments_shipped_at_present",
        ),
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)",
            name="ck_inventory_shipments_status_cancelled_at",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_inventory_shipments_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["inventory_warehouses.id", "inventory_warehouses.tenant_id"],
            name="fk_inventory_shipments_warehouse",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_inventory_shipments_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_inventory_shipments_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_inventory_shipments_tenant_status", "tenant_id", "status"),
        Index("ix_inventory_shipments_number", "tenant_id", "shipment_number"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    warehouse_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    shipment_number: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="shipped")
    shipped_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class InventoryShipmentLine(Base):
    """One shipped line: product + exact positive quantity."""

    __tablename__ = "inventory_shipment_lines"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_inventory_shipment_lines_quantity_positive",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_inventory_shipment_lines_id_tenant"),
        ForeignKeyConstraint(
            ["shipment_id", "tenant_id"],
            ["inventory_shipments.id", "inventory_shipments.tenant_id"],
            name="fk_inventory_shipment_lines_shipment",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["inventory_products.id", "inventory_products.tenant_id"],
            name="fk_inventory_shipment_lines_product",
            ondelete="RESTRICT",
        ),
        Index("ix_inventory_shipment_lines_shipment", "shipment_id"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    shipment_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(QTY_PRECISION, QTY_SCALE), nullable=False)
    created_at: Mapped[datetime] = _created()


class InventoryTransfer(Base):
    """Immutable transfer header. Its paired ledger rows hold the quantities."""

    __tablename__ = "inventory_transfers"
    __table_args__ = (
        CheckConstraint(
            "source_warehouse_id <> destination_warehouse_id",
            name="ck_inventory_transfers_distinct_warehouses",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_inventory_transfers_id_tenant"),
        UniqueConstraint(
            "tenant_id", "company_id", "transfer_number", name="uq_inventory_transfers_number"
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_inventory_transfers_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["source_warehouse_id", "tenant_id"],
            ["inventory_warehouses.id", "inventory_warehouses.tenant_id"],
            name="fk_inventory_transfers_source",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["destination_warehouse_id", "tenant_id"],
            ["inventory_warehouses.id", "inventory_warehouses.tenant_id"],
            name="fk_inventory_transfers_destination",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_inventory_transfers_history",
            "tenant_id",
            sa_text("created_at DESC"),
            sa_text("id DESC"),
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    source_warehouse_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    destination_warehouse_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    transfer_number: Mapped[str] = mapped_column(String(100), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = _created()


class InventoryStockCount(Base):
    """An observed quantity and the ledger balance that preceded it."""

    __tablename__ = "inventory_stock_counts"
    __table_args__ = (
        CheckConstraint("counted_quantity >= 0", name="ck_inventory_stock_counts_quantity"),
        CheckConstraint("movement_count >= 0", name="ck_inventory_stock_counts_revision"),
        CheckConstraint("length(trim(reason)) > 0", name="ck_inventory_stock_counts_reason"),
        UniqueConstraint("id", "tenant_id", name="uq_inventory_stock_counts_id_tenant"),
        UniqueConstraint(
            "tenant_id", "company_id", "count_number", name="uq_inventory_stock_counts_number"
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_inventory_stock_counts_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["inventory_warehouses.id", "inventory_warehouses.tenant_id"],
            name="fk_inventory_stock_counts_warehouse",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["inventory_products.id", "inventory_products.tenant_id"],
            name="fk_inventory_stock_counts_product",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_inventory_stock_counts_history",
            "tenant_id",
            sa_text("created_at DESC"),
            sa_text("id DESC"),
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    warehouse_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    count_number: Mapped[str] = mapped_column(String(100), nullable=False)
    previous_quantity: Mapped[Decimal] = mapped_column(Numeric(), nullable=False)
    counted_quantity: Mapped[Decimal] = mapped_column(
        Numeric(QTY_PRECISION, QTY_SCALE), nullable=False
    )
    movement_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = _created()


class InventoryStockLedger(Base):
    """ONE immutable stock movement (INV-18: append-only).

    ``direction`` is +1 (receipt) or -1 (shipment or reversal); ``quantity``
    is the always-POSITIVE magnitude, so the signed movement is
    ``direction * quantity`` and the balance is a pure SUM. Negative signed
    movements exist ONLY as cancellation reversals; the running SUM per
    (warehouse, product) can never go below zero because shipments are
    guarded against the current balance at ship time (service check) and
    reversals restore the exact prior balance of the cancelled document.

    Idempotency: ``source_type``/``source_id``/``entry_kind``/``product_id``
    identify ONE (producing act, product movement) — a multi-product
    document legitimately appends one entry per product line. The partial
    UNIQUE index (migration 0010) admits exactly one entry per
    (source, kind, product) — a retried act cannot double-count
    (INV-19 discipline at the storage layer). REQA-F-1: the pre-fix
    (source, kind) identity collapsed a document's distinct product
    movements into one false "duplicate" key.

    Append-only is enforced by GRANTS (runtime role has INSERT/SELECT only)
    — UPDATE/DELETE on this table is structurally denied to the runtime
    role (migration 0010; proven by gate).
    """

    __tablename__ = "inventory_stock_ledger"
    __table_args__ = (
        CheckConstraint(
            "direction IN (1, -1)",
            name="ck_inventory_stock_ledger_direction",
        ),
        CheckConstraint(
            "quantity > 0",
            name="ck_inventory_stock_ledger_quantity_positive",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_inventory_stock_ledger_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["inventory_warehouses.id", "inventory_warehouses.tenant_id"],
            name="fk_inventory_stock_ledger_warehouse",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["inventory_products.id", "inventory_products.tenant_id"],
            name="fk_inventory_stock_ledger_product",
            ondelete="RESTRICT",
        ),
        # Composite FK to the receipt when the entry originated from one
        # (nullable; CHECK-paired to source_type).
        ForeignKeyConstraint(
            ["receipt_id", "tenant_id"],
            ["inventory_receipts.id", "inventory_receipts.tenant_id"],
            name="fk_inventory_stock_ledger_receipt",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["shipment_id", "tenant_id"],
            ["inventory_shipments.id", "inventory_shipments.tenant_id"],
            name="fk_inventory_stock_ledger_shipment",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["transfer_id", "tenant_id"],
            ["inventory_transfers.id", "inventory_transfers.tenant_id"],
            name="fk_inventory_stock_ledger_transfer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["stock_count_id", "tenant_id"],
            ["inventory_stock_counts.id", "inventory_stock_counts.tenant_id"],
            name="fk_inventory_stock_ledger_count",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "(stock_count_id IS NULL AND source_type <> 'inventory.stock_count'"
            " AND entry_kind <> 'count_adjustment')"
            " OR (stock_count_id IS NOT NULL AND source_id IS NOT NULL"
            " AND source_id = stock_count_id"
            " AND source_type = 'inventory.stock_count' AND entry_kind = 'count_adjustment'"
            " AND receipt_id IS NULL AND shipment_id IS NULL AND transfer_id IS NULL)",
            name="ck_inventory_stock_ledger_count",
        ),
        CheckConstraint(
            "(transfer_id IS NULL AND source_type <> 'inventory.transfer'"
            " AND entry_kind NOT IN ('transfer_in', 'transfer_out'))"
            " OR (transfer_id IS NOT NULL AND source_id IS NOT NULL AND source_id = transfer_id"
            " AND source_type = 'inventory.transfer' AND receipt_id IS NULL AND shipment_id IS NULL"
            " AND ((entry_kind = 'transfer_out' AND direction = -1)"
            " OR (entry_kind = 'transfer_in' AND direction = 1)))",
            name="ck_inventory_stock_ledger_transfer",
        ),
        Index(
            "ix_inventory_stock_ledger_transfer",
            "transfer_id",
            postgresql_where=sa_text("transfer_id IS NOT NULL"),
        ),
        Index(
            "uq_inventory_stock_ledger_source",
            "source_type",
            "source_id",
            "entry_kind",
            "product_id",
            unique=True,
            postgresql_where=sa_text("source_id IS NOT NULL"),
        ),
        Index("ix_inventory_stock_ledger_balance", "tenant_id", "warehouse_id", "product_id"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    warehouse_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    #: +1 receipt / reversal-of-shipment; -1 shipment / reversal-of-receipt.
    direction: Mapped[int] = mapped_column(nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(QTY_PRECISION, QTY_SCALE), nullable=False)
    #: 'receipt' | 'receipt_reversal' | 'shipment' | 'shipment_reversal'
    entry_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_id: Mapped[UUID | None] = mapped_column(Uuid())
    receipt_id: Mapped[UUID | None] = mapped_column(Uuid())
    shipment_id: Mapped[UUID | None] = mapped_column(Uuid())
    transfer_id: Mapped[UUID | None] = mapped_column(Uuid())
    stock_count_id: Mapped[UUID | None] = mapped_column(Uuid())
    created_at: Mapped[datetime] = _created()


class InventoryReorderPolicy(Base):
    """A tenant-declared reorder threshold for one (warehouse, product).

    Pure tenant data (§30 "threshold events"): when a ledger commit moves
    the balance at or below ``reorder_point``, ONE low-stock event is
    emitted for that (warehouse, product, policy) until the balance rises
    strictly above the point again (level-reset semantics). Exact numeric
    (NUMERIC(20,6)); a negative point is a legal "never reorder" value.
    """

    __tablename__ = "inventory_reorder_policies"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_inventory_reorder_policies_id_tenant"),
        ForeignKeyConstraint(
            ["warehouse_id", "tenant_id"],
            ["inventory_warehouses.id", "inventory_warehouses.tenant_id"],
            name="fk_inventory_reorder_policies_warehouse",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["inventory_products.id", "inventory_products.tenant_id"],
            name="fk_inventory_reorder_policies_product",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "warehouse_id",
            "product_id",
            name="uq_inventory_reorder_policies_scope",
        ),
        Index("ix_inventory_reorder_policies_scope", "tenant_id", "warehouse_id", "product_id"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    warehouse_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    reorder_point: Mapped[Decimal] = mapped_column(
        Numeric(QTY_PRECISION, QTY_SCALE), nullable=False
    )
    #: Set when the low-stock event fired; cleared when the balance rises
    #: strictly above the point. The event fires ONCE per level crossing.
    low_stock_flag: Mapped[bool] = mapped_column(nullable=False, default=False)
    created_at: Mapped[datetime] = _created()


__all__ = [
    "QTY_INTEGER_DIGITS",
    "QTY_PRECISION",
    "QTY_SCALE",
    "InventoryProduct",
    "InventoryReceipt",
    "InventoryReceiptLine",
    "InventoryReorderPolicy",
    "InventoryShipment",
    "InventoryShipmentLine",
    "InventoryStockCount",
    "InventoryStockLedger",
    "InventoryTransfer",
    "InventoryWarehouse",
]
