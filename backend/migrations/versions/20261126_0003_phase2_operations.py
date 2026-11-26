"""Phase 2 operations schema: Inventory and Purchase with forced RLS.

Revision ID: 20261126_0003
Revises: 20261126_0002
Create Date: 2026-11-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261126_0003"
down_revision: str | Sequence[str] | None = "20261126_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NUMERIC_QTY = sa.Numeric(20, 6)

PHASE2_TENANT_TABLES: tuple[str, ...] = (
    "inventory_products",
    "inventory_warehouses",
    "inventory_stock_balances",
    "inventory_documents",
    "inventory_ledger_entries",
    "inventory_reorder_points",
    "purchase_orders",
    "purchase_order_lines",
    "purchase_bills",
    "purchase_bill_lines",
    "purchase_payments",
)

PHASE2_PERMISSIONS: tuple[tuple[str, str, str], ...] = (
    ("inventory.product.read", "inventory", "View inventory product catalog"),
    ("inventory.product.write", "inventory", "Create and manage inventory products"),
    ("inventory.stock.read", "inventory", "View warehouses, stock balances, and ledger history"),
    (
        "inventory.stock.write",
        "inventory",
        "Manage warehouses, receipts, shipments, transfers, counts, and reorder points",
    ),
    ("purchase.order.read", "purchase", "View purchase orders"),
    ("purchase.order.write", "purchase", "Create, edit, confirm, receive, and cancel POs"),
    ("purchase.bill.read", "purchase", "View vendor bills and supplier payments"),
    ("purchase.bill.write", "purchase", "Create, post, and void vendor bills"),
    ("purchase.payment.write", "purchase", "Record supplier payments against vendor bills"),
)


def _enable_forced_rls(table_name: str) -> None:
    op.execute(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY;')
    op.execute(f'ALTER TABLE "{table_name}" FORCE ROW LEVEL SECURITY;')
    op.execute(
        f"""
        CREATE POLICY tenant_isolation_{table_name} ON "{table_name}"
        USING (
            NULLIF(current_setting('app.tenant_id', true), '') IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
        )
        WITH CHECK (
            NULLIF(current_setting('app.tenant_id', true), '') IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
        );
        """
    )


def upgrade() -> None:
    # --- INVENTORY ---
    op.create_table(
        "inventory_products",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(24), nullable=False, server_default="EA"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_inv_products_tenant_id"),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_inv_products_tenant_sku"),
    )

    op.create_table(
        "inventory_warehouses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_inv_warehouses_tenant_id"),
        sa.UniqueConstraint("tenant_id", "company_id", "code", name="uq_inv_wh_company_code"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_inv_warehouses_company",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "inventory_stock_balances",
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("quantity_on_hand", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("movement_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("quantity_on_hand >= 0", name="ck_inv_balance_non_negative"),
        sa.CheckConstraint("movement_count >= 0", name="ck_inv_balance_moves_non_negative"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["inventory_warehouses.tenant_id", "inventory_warehouses.id"],
            name="fk_inv_balance_warehouse",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["inventory_products.tenant_id", "inventory_products.id"],
            name="fk_inv_balance_product",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "inventory_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("doc_type", sa.String(24), nullable=False),
        sa.Column("doc_number", sa.String(48), nullable=False),
        sa.Column("source_ref", sa.String(120), nullable=True),
        sa.Column("reversed_document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_inv_docs_tenant_id"),
        sa.UniqueConstraint("tenant_id", "company_id", "doc_number", name="uq_inv_docs_number"),
        sa.CheckConstraint(
            "doc_type IN ('receipt', 'shipment', 'transfer', 'stock_count', 'reversal')",
            name="ck_inv_docs_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_inv_docs_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reversed_document_id"],
            ["inventory_documents.tenant_id", "inventory_documents.id"],
            name="fk_inv_docs_reversed",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_inv_docs_idempotency",
        "inventory_documents",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_inv_docs_reversed_once",
        "inventory_documents",
        ["tenant_id", "reversed_document_id"],
        unique=True,
        postgresql_where=sa.text("reversed_document_id IS NOT NULL"),
    )

    op.create_table(
        "inventory_ledger_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("movement_type", sa.String(24), nullable=False),
        sa.Column("quantity_delta", NUMERIC_QTY, nullable=False),
        sa.Column("balance_after", NUMERIC_QTY, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "movement_type IN ('receipt', 'shipment', 'transfer_in', 'transfer_out', "
            "'adjustment', 'reversal')",
            name="ck_inv_ledger_type",
        ),
        sa.CheckConstraint("quantity_delta <> 0", name="ck_inv_ledger_nonzero"),
        sa.CheckConstraint("balance_after >= 0", name="ck_inv_ledger_balance_non_neg"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["inventory_documents.tenant_id", "inventory_documents.id"],
            name="fk_inv_ledger_doc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["inventory_warehouses.tenant_id", "inventory_warehouses.id"],
            name="fk_inv_ledger_warehouse",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["inventory_products.tenant_id", "inventory_products.id"],
            name="fk_inv_ledger_product",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_inv_ledger_wh_prod_created",
        "inventory_ledger_entries",
        ["tenant_id", "warehouse_id", "product_id", "created_at"],
    )

    op.create_table(
        "inventory_reorder_points",
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("min_quantity", NUMERIC_QTY, nullable=False),
        sa.CheckConstraint("min_quantity >= 0", name="ck_inv_reorder_non_neg"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["inventory_warehouses.tenant_id", "inventory_warehouses.id"],
            name="fk_inv_reorder_warehouse",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["inventory_products.tenant_id", "inventory_products.id"],
            name="fk_inv_reorder_product",
            ondelete="CASCADE",
        ),
    )

    # --- PURCHASE ---
    op.create_table(
        "purchase_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_number", sa.String(48), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("delivery_note", sa.Text(), nullable=True),
        sa.Column("subtotal", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("tax_total", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("grand_total", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_po_tenant_id"),
        sa.CheckConstraint(
            "status IN ('draft', 'confirmed', 'received', 'cancelled')",
            name="ck_po_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_po_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_po_party",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_po_company_number",
        "purchase_orders",
        ["tenant_id", "company_id", "order_number"],
        unique=True,
        postgresql_where=sa.text("order_number IS NOT NULL"),
    )
    op.create_index(
        "uq_po_idempotency",
        "purchase_orders",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "purchase_order_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("item_code", sa.String(64), nullable=True),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("unit", sa.String(24), nullable=False, server_default="EA"),
        sa.Column("quantity", NUMERIC_QTY, nullable=False),
        sa.Column("unit_price", NUMERIC_QTY, nullable=False),
        sa.Column("tax_rate", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("line_subtotal", NUMERIC_QTY, nullable=False),
        sa.Column("line_tax", NUMERIC_QTY, nullable=False),
        sa.Column("line_total", NUMERIC_QTY, nullable=False),
        sa.UniqueConstraint("tenant_id", "order_id", "line_no", name="uq_po_line_no"),
        sa.CheckConstraint("line_no >= 1", name="ck_po_line_no_pos"),
        sa.CheckConstraint("quantity > 0", name="ck_po_line_qty_pos"),
        sa.CheckConstraint("unit_price >= 0", name="ck_po_line_price_non_neg"),
        sa.CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="ck_po_line_tax_range"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["purchase_orders.tenant_id", "purchase_orders.id"],
            name="fk_po_lines_order",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "purchase_bills",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("bill_number", sa.String(48), nullable=True),
        sa.Column("vendor_ref", sa.String(120), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("bill_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("subtotal", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("tax_total", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("grand_total", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("amount_paid", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("amount_due", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pbill_tenant_id"),
        sa.CheckConstraint(
            "status IN ('draft', 'posted', 'partially_paid', 'paid', 'void')",
            name="ck_pbill_status",
        ),
        sa.CheckConstraint("amount_paid >= 0", name="ck_pbill_paid_non_neg"),
        sa.CheckConstraint("amount_due >= 0", name="ck_pbill_due_non_neg"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_pbill_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_pbill_party",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_order_id"],
            ["purchase_orders.tenant_id", "purchase_orders.id"],
            name="fk_pbill_source_order",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_pbill_company_number",
        "purchase_bills",
        ["tenant_id", "company_id", "bill_number"],
        unique=True,
        postgresql_where=sa.text("bill_number IS NOT NULL"),
    )
    op.create_index(
        "uq_pbill_idempotency",
        "purchase_bills",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "purchase_bill_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("bill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("item_code", sa.String(64), nullable=True),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("unit", sa.String(24), nullable=False, server_default="EA"),
        sa.Column("quantity", NUMERIC_QTY, nullable=False),
        sa.Column("unit_price", NUMERIC_QTY, nullable=False),
        sa.Column("tax_rate", NUMERIC_QTY, nullable=False, server_default="0"),
        sa.Column("line_subtotal", NUMERIC_QTY, nullable=False),
        sa.Column("line_tax", NUMERIC_QTY, nullable=False),
        sa.Column("line_total", NUMERIC_QTY, nullable=False),
        sa.UniqueConstraint("tenant_id", "bill_id", "line_no", name="uq_pbill_line_no"),
        sa.CheckConstraint("line_no >= 1", name="ck_pbill_line_no_pos"),
        sa.CheckConstraint("quantity > 0", name="ck_pbill_line_qty_pos"),
        sa.CheckConstraint("unit_price >= 0", name="ck_pbill_line_price_non_neg"),
        sa.CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="ck_pbill_line_tax_range"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "bill_id"],
            ["purchase_bills.tenant_id", "purchase_bills.id"],
            name="fk_pbill_lines_bill",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "purchase_payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("amount", NUMERIC_QTY, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("method", sa.String(32), nullable=False, server_default="bank_transfer"),
        sa.Column("reference", sa.String(120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("amount > 0", name="ck_ppay_positive"),
        sa.CheckConstraint(
            "method IN ('bank_transfer', 'cash', 'card', 'other')",
            name="ck_ppay_method",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_ppay_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "bill_id"],
            ["purchase_bills.tenant_id", "purchase_bills.id"],
            name="fk_ppay_bill",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_ppay_idempotency",
        "purchase_payments",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    permissions_table = sa.table(
        "permissions",
        sa.column("key", sa.String),
        sa.column("module", sa.String),
        sa.column("description", sa.String),
    )
    op.bulk_insert(
        permissions_table,
        [{"key": k, "module": m, "description": d} for k, m, d in PHASE2_PERMISSIONS],
    )

    for table_name in PHASE2_TENANT_TABLES:
        _enable_forced_rls(table_name)

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO corebase_app;"
    )
    op.execute("REVOKE UPDATE, DELETE ON TABLE audit_logs FROM corebase_app;")
    op.execute("REVOKE UPDATE, DELETE ON TABLE invoicing_payments FROM corebase_app;")
    op.execute("REVOKE UPDATE, DELETE ON TABLE inventory_ledger_entries FROM corebase_app;")
    op.execute("REVOKE UPDATE, DELETE ON TABLE purchase_payments FROM corebase_app;")
    op.execute("REVOKE INSERT, UPDATE, DELETE ON TABLE permissions FROM corebase_app;")


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k, _, _ in PHASE2_PERMISSIONS)
    op.execute(f"DELETE FROM permissions WHERE key IN ({keys});")
    for table_name in reversed(PHASE2_TENANT_TABLES):
        op.drop_table(table_name)
