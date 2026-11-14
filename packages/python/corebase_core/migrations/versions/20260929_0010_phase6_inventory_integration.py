"""Phase 6: Inventory + Integration platform v1 — §30 "5 — Inventory +
Integration platform v1" row executed per ADR-0022.

Revision ID: 0010_phase6_inventory
Revises: 0009_phase5_purchase
Create Date: 2026-09-29

ADR-0004 (module pattern), ADR-0019/0020/0021/0022, ARCHITECTURE §30, §18.2:

- eight tenant-owned Inventory tables + three tenant-owned Integration v1
  tables; every row belongs to exactly one tenant;
- COMPOSITE tenant-scoped foreign keys per ADR-0020: children reference
  parents via (parent_id, tenant_id) → (id, tenant_id), so cross-tenant
  references are structurally impossible even for the migrator;
- warehouses are branch-scoped (§30 "Warehouses (branch-scoped)"): composite
  FK to ``branches`` plus a tenancy CHECK; ``branches`` gains the additive
  UNIQUE (id, tenant_id) the FK target requires (guarded DO block —
  0001-0009 remain byte-identical, ADR-0001; ADR-0020 §3);
- products/UoM: the product's stock-keeping unit composite-FKs into the
  Foundation ``units_of_measure`` — no second unit system (§30
  "products/UoM");
- exact quantities: NUMERIC(20,6) with positive-CHECKs (INV-09 discipline
  applied to quantities) — never float;
- the stock ledger is APPEND-ONLY (INV-18): the runtime role gets
  INSERT/SELECT only — UPDATE/DELETE are structurally denied, so corrections
  are new reversing entries, never edits; the partial UNIQUE index over
  (source_type, source_id, entry_kind, product_id) makes each (producing
  act, product movement) idempotent at the storage layer (INV-19) — one
  entry per product line of a multi-product document (REQA-F-1: the
  act-only identity collapsed a document's distinct product movements into
  one false "duplicate" key);
- threshold data: per (warehouse, product) reorder points (tenant-declared,
  NUMERIC(20,6)); the ``inventory.stock.low`` event semantics are enforced
  in the service + proven by gates;
- Integration v1 (§18.2): ``integration_vault`` stores credentials as
  pgcrypto AES-256 blobs (envelope key arrives per statement as a bind
  parameter — never stored); ``integration_webhook_subscriptions`` holds the
  vault REFERENCE via composite FK; ``integration_webhook_deliveries`` is
  the append-only delivery log (INSERT/SELECT only — §18.2 "delivery log…
  replay from log");
- the runtime role both stores and RESOLVES vault material (§18.2: access
  "via connector runtime with audit" — the delivery runtime is the designed
  consumer): confidentiality rests on at-rest AES-256 (the envelope key is
  never stored in the database), FORCED RLS (another tenant's ciphertext is
  invisible even to the migrator-facing SELECT of a scoped session), and
  the registry audit trail — NOT on function-level denial;
- RLS enabled AND forced with the same fail-closed predicate as Phases 1-5
  (missing/invalid ``corebase.tenant_id`` yields zero rows and blocks
  writes); the migrator stays the single DDL path;
- the DDL mirrors ``corebase_inventory.models`` exactly (L3 alignment);
- forward-only: downgrade raises (chain discipline §41).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_phase6_inventory"
down_revision: str | None = "0009_phase5_purchase"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INVENTORY_TABLES = (
    "inventory_warehouses",
    "inventory_products",
    "inventory_receipts",
    "inventory_receipt_lines",
    "inventory_shipments",
    "inventory_shipment_lines",
    "inventory_stock_ledger",
    "inventory_reorder_policies",
)

INTEGRATION_TABLES = (
    "integration_vault",
    "integration_webhook_subscriptions",
    "integration_webhook_deliveries",
)


def upgrade() -> None:
    # --- additive uniqueness on a Phase 1 parent (composite-FK target) ------
    # Guarded for repeated/pre-provisioned environments, mirroring 0006/0007/
    # 0008's posture: the constraint ADDS integrity, never destroys data.
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_branches_id_tenant'
            ) THEN
                ALTER TABLE branches ADD CONSTRAINT uq_branches_id_tenant
                    UNIQUE (id, tenant_id);
            END IF;
        END $$;
        """
    )

    # --- inventory_warehouses -------------------------------------------------
    op.create_table(
        "inventory_warehouses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_inventory_warehouses_deactivate_after_create",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_inventory_warehouses_id_tenant"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_inventory_warehouses_tenant_code"),
    )
    op.create_index(
        "ix_inventory_warehouses_tenant_branch",
        "inventory_warehouses",
        ["tenant_id", "branch_id"],
    )

    # --- inventory_products -----------------------------------------------------
    op.create_table(
        "inventory_products",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("unit_of_measure_id", sa.Uuid(), nullable=False),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_inventory_products_id_tenant"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_inventory_products_tenant_code"),
    )
    op.create_index(
        "ix_inventory_products_tenant_code", "inventory_products", ["tenant_id", "code"]
    )

    # --- inventory_receipts --------------------------------------------------------
    op.create_table(
        "inventory_receipts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("receipt_number", sa.String(80), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('received', 'cancelled')",
            name="ck_inventory_receipts_status",
        ),
        # received_at is set by the receive act (creation); cancelled_at marks
        # the one-way cancelled transition. IMPLICATION, not biconditional:
        # a cancelled receipt KEEPS its received_at (historical fact).
        sa.CheckConstraint(
            "received_at IS NOT NULL",
            name="ck_inventory_receipts_received_at_present",
        ),
        sa.CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)",
            name="ck_inventory_receipts_status_cancelled_at",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_inventory_receipts_id_tenant"),
    )
    op.create_index(
        "ix_inventory_receipts_tenant_status", "inventory_receipts", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_inventory_receipts_number", "inventory_receipts", ["tenant_id", "receipt_number"]
    )

    # --- inventory_receipt_lines -------------------------------------------------------
    op.create_table(
        "inventory_receipt_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Numeric(20, 6), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("quantity > 0", name="ck_inventory_receipt_lines_quantity_positive"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_inventory_receipt_lines_id_tenant"),
    )
    op.create_index("ix_inventory_receipt_lines_receipt", "inventory_receipt_lines", ["receipt_id"])

    # --- inventory_shipments --------------------------------------------------------------
    op.create_table(
        "inventory_shipments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("shipment_number", sa.String(80), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('shipped', 'cancelled')",
            name="ck_inventory_shipments_status",
        ),
        # shipped_at is set by the ship act (creation); cancelled_at marks
        # the one-way cancelled transition. IMPLICATION, not biconditional:
        # a cancelled shipment KEEPS its shipped_at (historical fact).
        sa.CheckConstraint(
            "shipped_at IS NOT NULL",
            name="ck_inventory_shipments_shipped_at_present",
        ),
        sa.CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)",
            name="ck_inventory_shipments_status_cancelled_at",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_inventory_shipments_id_tenant"),
    )
    op.create_index(
        "ix_inventory_shipments_tenant_status", "inventory_shipments", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_inventory_shipments_number", "inventory_shipments", ["tenant_id", "shipment_number"]
    )

    # --- inventory_shipment_lines ------------------------------------------------------------
    op.create_table(
        "inventory_shipment_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Numeric(20, 6), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("quantity > 0", name="ck_inventory_shipment_lines_quantity_positive"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_inventory_shipment_lines_id_tenant"),
    )
    op.create_index(
        "ix_inventory_shipment_lines_shipment", "inventory_shipment_lines", ["shipment_id"]
    )

    # --- inventory_stock_ledger (APPEND-ONLY, INV-18) -------------------------------------------
    op.create_table(
        "inventory_stock_ledger",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("direction", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Numeric(20, 6), nullable=False),
        sa.Column("entry_kind", sa.String(30), nullable=False),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("receipt_id", sa.Uuid(), nullable=True),
        sa.Column("shipment_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "direction IN (1, -1)",
            name="ck_inventory_stock_ledger_direction",
        ),
        sa.CheckConstraint(
            "quantity > 0",
            name="ck_inventory_stock_ledger_quantity_positive",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_inventory_stock_ledger_id_tenant"),
    )
    # Idempotency backstop (INV-19): exactly ONE ledger entry per
    # (producing act, product movement) — a multi-product document appends
    # one entry per product line (REQA-F-1). NULL source_id rows (if any
    # ever exist) stay unconstrained — PostgreSQL treats NULLs as distinct
    # in a partial-index predicate.
    op.create_index(
        "uq_inventory_stock_ledger_source",
        "inventory_stock_ledger",
        ["source_type", "source_id", "entry_kind", "product_id"],
        unique=True,
        postgresql_where=sa.text("source_id IS NOT NULL"),
    )
    op.create_index(
        "ix_inventory_stock_ledger_balance",
        "inventory_stock_ledger",
        ["tenant_id", "warehouse_id", "product_id"],
    )

    # --- inventory_reorder_policies ---------------------------------------------------------------
    op.create_table(
        "inventory_reorder_policies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("reorder_point", sa.Numeric(20, 6), nullable=False),
        sa.Column("low_stock_flag", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_inventory_reorder_policies_id_tenant"),
        sa.UniqueConstraint(
            "tenant_id",
            "warehouse_id",
            "product_id",
            name="uq_inventory_reorder_policies_scope",
        ),
    )
    op.create_index(
        "ix_inventory_reorder_policies_scope",
        "inventory_reorder_policies",
        ["tenant_id", "warehouse_id", "product_id"],
    )

    # --- integration_vault (§18.2 credential vaulting) ---
    op.create_table(
        "integration_vault",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        # pgcrypto AES-256 blob; the envelope key NEVER lives in the database
        # (it arrives per statement as a bind parameter from settings).
        sa.Column("secret_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_integration_vault_id_tenant"),
    )

    # --- integration_webhook_subscriptions ---
    op.create_table(
        "integration_webhook_subscriptions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("endpoint_url", sa.String(500), nullable=False),
        sa.Column("event_filters", postgresql.JSONB(), nullable=False),
        # Vault REFERENCE — never plaintext (CredentialRef doctrine, §18.2).
        sa.Column("signing_credential_ref", sa.Uuid(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "max_retries >= 0 AND max_retries <= 20",
            name="ck_integration_webhook_subscriptions_max_retries",
        ),
        sa.UniqueConstraint(
            "id", "tenant_id", name="uq_integration_webhook_subscriptions_id_tenant"
        ),
    )
    op.create_index(
        "ix_integration_webhook_subscriptions_active",
        "integration_webhook_subscriptions",
        ["tenant_id", "active"],
    )

    # --- integration_webhook_deliveries (append-only delivery log) ---
    op.create_table(
        "integration_webhook_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("event_name", sa.String(200), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column(
            "attempted_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('delivered', 'failed', 'exhausted')",
            name="ck_integration_webhook_deliveries_outcome",
        ),
        sa.CheckConstraint(
            "attempt >= 1",
            name="ck_integration_webhook_deliveries_attempt_positive",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_integration_webhook_deliveries_id_tenant"),
    )
    op.create_index(
        "ix_integration_webhook_deliveries_subscription",
        "integration_webhook_deliveries",
        ["subscription_id", "attempted_at"],
    )
    # Delivered-success uniqueness (INV-19, DB-backed): at most ONE
    # committed 'delivered' row per (subscription, event) — the structural
    # backstop behind the dispatcher's advisory-claim serialization. Failed
    # attempts (the retry ladder) are deliberately NOT unique: every try is
    # logged. PostgreSQL-specific partial UNIQUE, migration-owned (§15 of
    # the remediation contract: derived from this table's live semantics).
    op.create_index(
        "uq_integration_webhook_deliveries_success",
        "integration_webhook_deliveries",
        ["subscription_id", "event_id"],
        unique=True,
        postgresql_where=sa.text("outcome = 'delivered'"),
    )

    # --- composite tenant-scoped foreign keys (ADR-0020 §2) ---------------------------
    op.create_foreign_key(
        "fk_inventory_warehouses_branch",
        "inventory_warehouses",
        "branches",
        ["branch_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_warehouses_company",
        "inventory_warehouses",
        "companies",
        ["company_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_products_uom",
        "inventory_products",
        "units_of_measure",
        ["unit_of_measure_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_receipts_warehouse",
        "inventory_receipts",
        "inventory_warehouses",
        ["warehouse_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_receipts_company",
        "inventory_receipts",
        "companies",
        ["company_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_receipts_owner",
        "inventory_receipts",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_receipt_lines_receipt",
        "inventory_receipt_lines",
        "inventory_receipts",
        ["receipt_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_receipt_lines_product",
        "inventory_receipt_lines",
        "inventory_products",
        ["product_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_shipments_warehouse",
        "inventory_shipments",
        "inventory_warehouses",
        ["warehouse_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_shipments_company",
        "inventory_shipments",
        "companies",
        ["company_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_shipments_owner",
        "inventory_shipments",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_shipment_lines_shipment",
        "inventory_shipment_lines",
        "inventory_shipments",
        ["shipment_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_shipment_lines_product",
        "inventory_shipment_lines",
        "inventory_products",
        ["product_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_stock_ledger_warehouse",
        "inventory_stock_ledger",
        "inventory_warehouses",
        ["warehouse_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_stock_ledger_product",
        "inventory_stock_ledger",
        "inventory_products",
        ["product_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_stock_ledger_receipt",
        "inventory_stock_ledger",
        "inventory_receipts",
        ["receipt_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_stock_ledger_shipment",
        "inventory_stock_ledger",
        "inventory_shipments",
        ["shipment_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_reorder_policies_warehouse",
        "inventory_reorder_policies",
        "inventory_warehouses",
        ["warehouse_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inventory_reorder_policies_product",
        "inventory_reorder_policies",
        "inventory_products",
        ["product_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_integration_webhook_subscriptions_credential",
        "integration_webhook_subscriptions",
        "integration_vault",
        ["signing_credential_ref", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_integration_webhook_deliveries_subscription",
        "integration_webhook_deliveries",
        "integration_webhook_subscriptions",
        ["subscription_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )

    # ==========================================================================
    # RLS: enabled AND forced, fail-closed predicate identical to Phase 1-5.
    # ==========================================================================
    for table in INVENTORY_TABLES + INTEGRATION_TABLES:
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

    # Runtime role grants:
    # - full DML on catalog/document/policy/subscription tables;
    # - INSERT+SELECT ONLY on the two append-only tables (INV-18: corrections
    #   are new entries — UPDATE/DELETE are structurally denied);
    # - INSERT+SELECT on the vault (secret creation runs under the runtime
    #   role). pgcrypto encrypt/decrypt are executable by the runtime role:
    #   the §18.2-designed delivery path resolves signing secrets through
    #   this connection. Confidentiality rests on at-rest AES-256 with the
    #   envelope key held OUTSIDE the database (the key arrives per statement
    #   as a bind parameter and is never stored), FORCED RLS, and the audit
    #   trail — function-level denial is NOT a boundary here.
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        + ", ".join(
            (
                "inventory_warehouses",
                "inventory_products",
                "inventory_receipts",
                "inventory_receipt_lines",
                "inventory_shipments",
                "inventory_shipment_lines",
                "inventory_reorder_policies",
                "integration_webhook_subscriptions",
            )
        )
        + " TO corebase_app"
    )
    op.execute(
        "GRANT SELECT, INSERT ON inventory_stock_ledger,"
        " integration_webhook_deliveries TO corebase_app"
    )
    op.execute("GRANT SELECT, INSERT ON integration_vault TO corebase_app")
    # pgcrypto encrypt/decrypt are executable by the runtime role (secret
    # creation + the §18.2-designed runtime delivery path). Tenant scoping
    # comes from FORCED RLS; function denial is NOT a security boundary here.
    # NOTE: pgcrypto's pgp_sym_encrypt/decrypt live in the pg_catalog-compatible
    # pgcrypto extension namespace and are executable by PUBLIC once the
    # extension exists — this explicit grant documents the posture and is
    # harmless if redundant.
    op.execute(
        "GRANT EXECUTE ON FUNCTION pgp_sym_encrypt(text, text, text)"
        ", pgp_sym_decrypt(bytea, text, text) TO corebase_app"
    )
    # Vault rows are RLS-forced like every tenant table: a secret belongs to
    # exactly the tenant whose context inserted it.


def downgrade() -> None:
    # Forward-only discipline (§41): the chain never destroys schema objects
    # or tenant data on downgrade.
    raise NotImplementedError("Phase 6 chain is forward-only (§41)")
