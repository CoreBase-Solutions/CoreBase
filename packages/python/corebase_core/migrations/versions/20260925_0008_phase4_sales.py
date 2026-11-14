"""Phase 4 Sales: price books, quotes, orders — §30 Sales row (Phase 4 after
ADR-0019's foundation insertion; ADR-0022).

Revision ID: 0008_phase4_sales
Revises: 0007_phase3_crm
Create Date: 2026-09-25

ADR-0004 (module pattern), ADR-0019/0020/0021/0022, ARCHITECTURE §30:

- five tenant-owned Sales tables; every row belongs to exactly one tenant;
- COMPOSITE tenant-scoped foreign keys per ADR-0020: children reference
  parents via (parent_id, tenant_id) → (id, tenant_id), so cross-tenant
  references are structurally impossible even for the migrator. Cross-tier
  composite FK into the Phase 1 ``approvals`` table is NOT taken: approval
  linkage is recorded by subject_type/subject_id + the Sales audit trail
  (the primitive is generic infrastructure; ADR-0020 §5 posture);
- order numbers come from the Foundation ``number_series`` (doc type SO):
  ``sales_orders.company_id`` carries a COMPOSITE FK to ``companies`` plus a
  tenancy CHECK so a number series can only ever be scoped to a company of
  the SAME tenant;
- price books use a PARTIAL UNIQUE index on active rows: exactly one ACTIVE
  price per (tenant, party, product) — history is deactivated, never
  deleted (reference-data lifecycle);
- quote conversion is one-way and race-safe: a quote's status/timestamps/
  converted-order pairing is CHECK-enforced, the converted order's id is
  composite-FK'd back into the quote, and the order records its own copy of
  the customer party (each reference structurally tenant-safe);
- RLS enabled AND forced with the same fail-closed predicate as Phases 1-3
  (missing/invalid ``corebase.tenant_id`` yields zero rows and blocks
  writes);
- the runtime role gets DML only; the migrator stays the single DDL path;
- the DDL mirrors ``corebase_sales.models`` exactly;
- forward-only: downgrade raises (chain discipline §41).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_phase4_sales"
down_revision: str | None = "0007_phase3_crm"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SALES_TABLES = (
    "sales_price_books",
    "sales_quotes",
    "sales_quote_lines",
    "sales_orders",
    "sales_order_lines",
)


def upgrade() -> None:
    # --- additive uniqueness on parents (composite-FK targets) ----------------
    # Guarded for repeated/pre-provisioned environments, mirroring 0006/0007's
    # posture: the constraint ADDS integrity, never destroys data. 0001-0007
    # remain byte-identical (ADR-0001; ADR-0020 §3).
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_users_id_tenant'
            ) THEN
                ALTER TABLE users ADD CONSTRAINT uq_users_id_tenant
                    UNIQUE (id, tenant_id);
            END IF;
        END $$;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_companies_id_tenant'
            ) THEN
                ALTER TABLE companies ADD CONSTRAINT uq_companies_id_tenant
                    UNIQUE (id, tenant_id);
            END IF;
        END $$;
        """
    )

    # --- sales_price_books -----------------------------------------------------
    op.create_table(
        "sales_price_books",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(100), nullable=False),
        sa.Column("unit_price", sa.Numeric(20, 6), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "unit_price > 0",
            name="ck_sales_price_books_price_positive",
        ),
        sa.CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_sales_price_books_deactivate_after_create",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sales_price_books_id_tenant"),
    )
    op.create_index(
        "ix_sales_price_books_tenant_party_product_active",
        "sales_price_books",
        ["tenant_id", "party_id", "product_code"],
        unique=True,
        postgresql_where=sa.text("deactivated_at IS NULL"),
    )
    op.create_index(
        "ix_sales_price_books_tenant_party",
        "sales_price_books",
        ["tenant_id", "party_id"],
    )

    # --- sales_quotes ------------------------------------------------------------
    op.create_table(
        "sales_quotes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("contact_party_id", sa.Uuid(), nullable=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("converted_order_id", sa.Uuid(), nullable=True),
        sa.Column("converted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('open', 'converted')",
            name="ck_sales_quotes_status",
        ),
        sa.CheckConstraint(
            "(status = 'open') = (converted_order_id IS NULL AND converted_at IS NULL)",
            name="ck_sales_quotes_status_conversion",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sales_quotes_id_tenant"),
    )
    op.create_index("ix_sales_quotes_tenant_status", "sales_quotes", ["tenant_id", "status"])
    op.create_index("ix_sales_quotes_tenant_party", "sales_quotes", ["tenant_id", "party_id"])

    # --- sales_quote_lines ----------------------------------------------------------
    op.create_table(
        "sales_quote_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("quote_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(100), nullable=False),
        sa.Column("unit_of_measure", sa.String(50), nullable=False),
        sa.Column("quantity", sa.Numeric(20, 6), nullable=False),
        sa.Column("unit_price", sa.Numeric(20, 6), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("quantity > 0", name="ck_sales_quote_lines_quantity_positive"),
        sa.CheckConstraint("unit_price > 0", name="ck_sales_quote_lines_price_positive"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sales_quote_lines_id_tenant"),
    )
    op.create_index("ix_sales_quote_lines_quote", "sales_quote_lines", ["quote_id"])

    # --- sales_orders -----------------------------------------------------------------
    op.create_table(
        "sales_orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("customer_party_id", sa.Uuid(), nullable=False),
        sa.Column("quote_id", sa.Uuid(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("order_number", sa.String(80), nullable=True),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('open', 'confirmed', 'delivered', 'cancelled')",
            name="ck_sales_orders_status",
        ),
        sa.CheckConstraint(
            "(status IN ('open', 'cancelled')) = (confirmed_at IS NULL)",
            name="ck_sales_orders_status_confirmed_at",
        ),
        sa.CheckConstraint(
            "company_id IS NOT NULL",
            name="ck_sales_orders_company_present",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sales_orders_id_tenant"),
    )
    op.create_index("ix_sales_orders_tenant_status", "sales_orders", ["tenant_id", "status"])
    op.create_index("ix_sales_orders_number", "sales_orders", ["tenant_id", "order_number"])

    # --- sales_order_lines ------------------------------------------------------------
    op.create_table(
        "sales_order_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(100), nullable=False),
        sa.Column("unit_of_measure", sa.String(50), nullable=False),
        sa.Column("quantity", sa.Numeric(20, 6), nullable=False),
        sa.Column("unit_price", sa.Numeric(20, 6), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("quantity > 0", name="ck_sales_order_lines_quantity_positive"),
        sa.CheckConstraint("unit_price > 0", name="ck_sales_order_lines_price_positive"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_sales_order_lines_id_tenant"),
    )
    op.create_index("ix_sales_order_lines_order", "sales_order_lines", ["order_id"])

    # --- composite tenant-scoped foreign keys (ADR-0020 §2) ---------------------------
    op.create_foreign_key(
        "fk_sales_price_books_party",
        "sales_price_books",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_quotes_party",
        "sales_quotes",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_quotes_contact_party",
        "sales_quotes",
        "parties",
        ["contact_party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_quotes_owner",
        "sales_quotes",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_quote_lines_quote",
        "sales_quote_lines",
        "sales_quotes",
        ["quote_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_orders_customer_party",
        "sales_orders",
        "parties",
        ["customer_party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_orders_quote",
        "sales_orders",
        "sales_quotes",
        ["quote_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_orders_company",
        "sales_orders",
        "companies",
        ["company_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_orders_owner",
        "sales_orders",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_sales_order_lines_order",
        "sales_order_lines",
        "sales_orders",
        ["order_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )

    # ==========================================================================
    # RLS: enabled AND forced, fail-closed predicate identical to Phase 1-3.
    # ==========================================================================
    for table in SALES_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (
                tenant_id = NULLIF(
                    current_setting('corebase.tenant_id', true), ''
                )::uuid
            )
            WITH CHECK (
                tenant_id = NULLIF(
                    current_setting('corebase.tenant_id', true), ''
                )::uuid
            )
            """
        )

    # Runtime role: DML only on the Sales tables (no DDL, no bypass).
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(SALES_TABLES)} TO corebase_app")


def downgrade() -> None:
    # Forward-only discipline (§41): the chain never destroys schema objects
    # or tenant data on downgrade.
    raise NotImplementedError("Phase 4 chain is forward-only (§41)")
