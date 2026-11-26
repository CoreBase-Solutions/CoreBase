"""Phase 1 commercial wedge schema: CRM, Sales, and Invoicing with forced RLS.

Revision ID: 20261126_0002
Revises: 20261126_0001
Create Date: 2026-11-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261126_0002"
down_revision: str | Sequence[str] | None = "20261126_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NUMERIC_MONEY = sa.Numeric(20, 6)

PHASE1_TENANT_TABLES: tuple[str, ...] = (
    "crm_deals",
    "crm_activities",
    "sales_prices",
    "sales_quotations",
    "sales_quotation_lines",
    "sales_orders",
    "sales_order_lines",
    "invoicing_invoices",
    "invoicing_invoice_lines",
    "invoicing_payments",
)

PHASE1_PERMISSIONS: tuple[tuple[str, str, str], ...] = (
    ("crm.deal.read", "crm", "View CRM deals and activities"),
    ("crm.deal.write", "crm", "Create and update CRM deals and activities"),
    ("sales.price.read", "sales", "View customer price lists"),
    ("sales.price.write", "sales", "Create and manage customer price lists"),
    ("sales.quote.read", "sales", "View sales quotations"),
    ("sales.quote.write", "sales", "Create, edit, and convert sales quotations"),
    ("sales.order.read", "sales", "View sales orders"),
    ("sales.order.write", "sales", "Create, edit, confirm, deliver, and cancel sales orders"),
    ("invoicing.invoice.read", "invoicing", "View customer invoices, credit notes, and payments"),
    (
        "invoicing.invoice.write",
        "invoicing",
        "Create, issue, void, and credit customer invoices",
    ),
    ("invoicing.payment.write", "invoicing", "Record customer payments against invoices"),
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
    # --- CRM ---
    op.create_table(
        "crm_deals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("stage", sa.String(24), nullable=False, server_default="new"),
        sa.Column("amount", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("expected_close_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_crm_deals_tenant_id"),
        sa.CheckConstraint(
            "stage IN ('new', 'qualified', 'proposal', 'won', 'lost')",
            name="ck_crm_deals_stage",
        ),
        sa.CheckConstraint("amount >= 0", name="ck_crm_deals_amount_non_negative"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_crm_deals_party",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_id"],
            ["users.tenant_id", "users.id"],
            name="fk_crm_deals_owner",
            ondelete="SET NULL",
        ),
    )
    op.create_index("ix_crm_deals_tenant_stage", "crm_deals", ["tenant_id", "stage"])

    op.create_table(
        "crm_activities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("deal_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False, server_default="note"),
        sa.Column("summary", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "kind IN ('note', 'call', 'meeting', 'email')",
            name="ck_crm_activities_kind",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_crm_activities_party",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "deal_id"],
            ["crm_deals.tenant_id", "crm_deals.id"],
            name="fk_crm_activities_deal",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "author_id"],
            ["users.tenant_id", "users.id"],
            name="fk_crm_activities_author",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_crm_activities_party", "crm_activities", ["tenant_id", "party_id"])

    # --- SALES ---
    op.create_table(
        "sales_prices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("item_code", sa.String(64), nullable=False),
        sa.Column("description", sa.String(250), nullable=False),
        sa.Column("unit", sa.String(24), nullable=False, server_default="EA"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("unit_price", NUMERIC_MONEY, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("unit_price >= 0", name="ck_sales_prices_non_negative"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_sales_prices_party",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_sales_prices_active_item",
        "sales_prices",
        ["tenant_id", "party_id", "item_code", "currency"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    op.create_table(
        "sales_quotations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reference", sa.String(48), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("subtotal", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("tax_total", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("grand_total", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_sales_quotations_tenant_id"),
        sa.UniqueConstraint("tenant_id", "company_id", "reference", name="uq_sales_quotes_ref"),
        sa.CheckConstraint(
            "status IN ('open', 'converted', 'cancelled')",
            name="ck_sales_quotations_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_sales_quotations_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_sales_quotations_party",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_sales_quotes_idempotency",
        "sales_quotations",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "sales_quotation_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quotation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("item_code", sa.String(64), nullable=True),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("unit", sa.String(24), nullable=False, server_default="EA"),
        sa.Column("quantity", NUMERIC_MONEY, nullable=False),
        sa.Column("unit_price", NUMERIC_MONEY, nullable=False),
        sa.Column("tax_rate", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("line_subtotal", NUMERIC_MONEY, nullable=False),
        sa.Column("line_tax", NUMERIC_MONEY, nullable=False),
        sa.Column("line_total", NUMERIC_MONEY, nullable=False),
        sa.UniqueConstraint("tenant_id", "quotation_id", "line_no", name="uq_quote_line_no"),
        sa.CheckConstraint("line_no >= 1", name="ck_quote_line_no_pos"),
        sa.CheckConstraint("quantity > 0", name="ck_quote_line_qty_pos"),
        sa.CheckConstraint("unit_price >= 0", name="ck_quote_line_price_non_neg"),
        sa.CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="ck_quote_line_tax_range"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quotation_id"],
            ["sales_quotations.tenant_id", "sales_quotations.id"],
            name="fk_quote_lines_quotation",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "sales_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_quotation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("order_number", sa.String(48), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("subtotal", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("tax_total", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("grand_total", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_sales_orders_tenant_id"),
        sa.CheckConstraint(
            "status IN ('draft', 'confirmed', 'delivered', 'cancelled')",
            name="ck_sales_orders_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_sales_orders_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_sales_orders_party",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_quotation_id"],
            ["sales_quotations.tenant_id", "sales_quotations.id"],
            name="fk_sales_orders_source_quote",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_sales_orders_company_number",
        "sales_orders",
        ["tenant_id", "company_id", "order_number"],
        unique=True,
        postgresql_where=sa.text("order_number IS NOT NULL"),
    )
    op.create_index(
        "uq_sales_orders_source_quote",
        "sales_orders",
        ["tenant_id", "source_quotation_id"],
        unique=True,
        postgresql_where=sa.text("source_quotation_id IS NOT NULL"),
    )
    op.create_index(
        "uq_sales_orders_idempotency",
        "sales_orders",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "sales_order_lines",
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
        sa.Column("quantity", NUMERIC_MONEY, nullable=False),
        sa.Column("unit_price", NUMERIC_MONEY, nullable=False),
        sa.Column("tax_rate", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("line_subtotal", NUMERIC_MONEY, nullable=False),
        sa.Column("line_tax", NUMERIC_MONEY, nullable=False),
        sa.Column("line_total", NUMERIC_MONEY, nullable=False),
        sa.UniqueConstraint("tenant_id", "order_id", "line_no", name="uq_order_line_no"),
        sa.CheckConstraint("line_no >= 1", name="ck_order_line_no_pos"),
        sa.CheckConstraint("quantity > 0", name="ck_order_line_qty_pos"),
        sa.CheckConstraint("unit_price >= 0", name="ck_order_line_price_non_neg"),
        sa.CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="ck_order_line_tax_range"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["sales_orders.tenant_id", "sales_orders.id"],
            name="fk_order_lines_order",
            ondelete="CASCADE",
        ),
    )

    # --- INVOICING & PAYMENTS ---
    op.create_table(
        "invoicing_invoices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("doc_type", sa.String(16), nullable=False, server_default="invoice"),
        sa.Column("credited_invoice_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_ref", sa.String(120), nullable=True),
        sa.Column("invoice_number", sa.String(48), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("subtotal", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("tax_total", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("grand_total", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("amount_paid", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("amount_due", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_invoicing_invoices_tenant_id"),
        sa.CheckConstraint(
            "doc_type IN ('invoice', 'credit_note')",
            name="ck_invoicing_doc_type",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'issued', 'partially_paid', 'paid', 'void')",
            name="ck_invoicing_status",
        ),
        sa.CheckConstraint("amount_paid >= 0", name="ck_invoicing_paid_non_neg"),
        sa.CheckConstraint("amount_due >= 0", name="ck_invoicing_due_non_neg"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_invoicing_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_invoicing_party",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "credited_invoice_id"],
            ["invoicing_invoices.tenant_id", "invoicing_invoices.id"],
            name="fk_invoicing_credited",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_invoicing_company_number",
        "invoicing_invoices",
        ["tenant_id", "company_id", "invoice_number"],
        unique=True,
        postgresql_where=sa.text("invoice_number IS NOT NULL"),
    )
    op.create_index(
        "uq_invoicing_idempotency",
        "invoicing_invoices",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_invoicing_status_due",
        "invoicing_invoices",
        ["tenant_id", "status", "due_date"],
    )

    op.create_table(
        "invoicing_invoice_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("item_code", sa.String(64), nullable=True),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("unit", sa.String(24), nullable=False, server_default="EA"),
        sa.Column("quantity", NUMERIC_MONEY, nullable=False),
        sa.Column("unit_price", NUMERIC_MONEY, nullable=False),
        sa.Column("tax_rate", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("line_subtotal", NUMERIC_MONEY, nullable=False),
        sa.Column("line_tax", NUMERIC_MONEY, nullable=False),
        sa.Column("line_total", NUMERIC_MONEY, nullable=False),
        sa.UniqueConstraint("tenant_id", "invoice_id", "line_no", name="uq_inv_line_no"),
        sa.CheckConstraint("line_no >= 1", name="ck_inv_line_no_pos"),
        sa.CheckConstraint("quantity > 0", name="ck_inv_line_qty_pos"),
        sa.CheckConstraint("unit_price >= 0", name="ck_inv_line_price_non_neg"),
        sa.CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="ck_inv_line_tax_range"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoicing_invoices.tenant_id", "invoicing_invoices.id"],
            name="fk_inv_lines_invoice",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "invoicing_payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("amount", NUMERIC_MONEY, nullable=False),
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
        sa.CheckConstraint("amount > 0", name="ck_invoicing_payment_positive"),
        sa.CheckConstraint(
            "method IN ('bank_transfer', 'cash', 'card', 'other')",
            name="ck_invoicing_payment_method",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_invoicing_payments_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoicing_invoices.tenant_id", "invoicing_invoices.id"],
            name="fk_invoicing_payments_invoice",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_invoicing_payments_idempotency",
        "invoicing_payments",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_invoicing_payments_invoice",
        "invoicing_payments",
        ["tenant_id", "invoice_id"],
    )

    # Seed Phase 1 permissions
    permissions_table = sa.table(
        "permissions",
        sa.column("key", sa.String),
        sa.column("module", sa.String),
        sa.column("description", sa.String),
    )
    op.bulk_insert(
        permissions_table,
        [{"key": k, "module": m, "description": d} for k, m, d in PHASE1_PERMISSIONS],
    )

    # Enforce forced RLS on all Phase 1 tables
    for table_name in PHASE1_TENANT_TABLES:
        _enable_forced_rls(table_name)

    # Grant least-privilege runtime access; payments are append-only
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO corebase_app;"
    )
    op.execute("REVOKE UPDATE, DELETE ON TABLE audit_logs FROM corebase_app;")
    op.execute("REVOKE UPDATE, DELETE ON TABLE invoicing_payments FROM corebase_app;")
    op.execute("REVOKE INSERT, UPDATE, DELETE ON TABLE permissions FROM corebase_app;")


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k, _, _ in PHASE1_PERMISSIONS)
    op.execute(f"DELETE FROM permissions WHERE key IN ({keys});")
    for table_name in reversed(PHASE1_TENANT_TABLES):
        op.drop_table(table_name)
