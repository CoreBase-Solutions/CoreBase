"""Phase 5 Purchase: vendors, RFQs, purchase orders — §30 Purchase row
("4 — Purchase" executed as Phase 5 after ADR-0019's insertion; ADR-0022).

Revision ID: 0009_phase5_purchase
Revises: 0008_phase4_sales
Create Date: 2026-09-26

ADR-0004 (module pattern), ADR-0019/0020/0021/0022, ARCHITECTURE §30:

- five tenant-owned Purchase tables; every row belongs to exactly one tenant;
- COMPOSITE tenant-scoped foreign keys per ADR-0020: children reference
  parents via (parent_id, tenant_id) → (id, tenant_id), so cross-tenant
  references are structurally impossible even for the migrator. Vendors are
  Party-role projections (ADR-0021 §3): ``purchase_vendors`` anchors an
  organization Party via composite FK — NO Foundation schema fork. Cross-tier
  composite FK into the Phase 1 ``approvals`` table is NOT taken: approval
  linkage is recorded by subject_type/subject_id + the Purchase audit trail
  (the primitive is generic infrastructure; ADR-0020 §5 posture);
- PO numbers come from the Foundation ``number_series`` (doc type PO):
  ``purchase_orders.company_id`` carries a COMPOSITE FK to ``companies``
  plus a tenancy CHECK so a number series can only ever be scoped to a
  company of the SAME tenant;
- RFQ award is one-way and race-safe: an RFQ's status/timestamps/awarded-
  order pairing is CHECK-enforced, the awarded order's id is composite-FK'd
  back into the RFQ, and the order records its own copy of the vendor party
  (each reference structurally tenant-safe);
- exact money: NUMERIC(20,6) + CHAR(3) currency with positive-CHECKs
  (INV-09; §19.1) — never float;
- RLS enabled AND forced with the same fail-closed predicate as Phases 1-4
  (missing/invalid ``corebase.tenant_id`` yields zero rows and blocks
  writes);
- the runtime role gets DML only; the migrator stays the single DDL path;
- the DDL mirrors ``corebase_purchase.models`` exactly;
- forward-only: downgrade raises (chain discipline §41).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_phase5_purchase"
down_revision: str | None = "0008_phase4_sales"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PURCHASE_TABLES = (
    "purchase_vendors",
    "purchase_rfqs",
    "purchase_rfq_lines",
    "purchase_orders",
    "purchase_order_lines",
)


def upgrade() -> None:
    # --- purchase_vendors -------------------------------------------------------
    op.create_table(
        "purchase_vendors",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("vendor_code", sa.String(100), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_purchase_vendors_deactivate_after_create",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_vendors_id_tenant"),
    )
    op.create_index(
        "ix_purchase_vendors_tenant_party", "purchase_vendors", ["tenant_id", "party_id"]
    )

    # --- purchase_rfqs ------------------------------------------------------------
    op.create_table(
        "purchase_rfqs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("vendor_party_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("awarded_order_id", sa.Uuid(), nullable=True),
        sa.Column("awarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'sent', 'awarded', 'cancelled')",
            name="ck_purchase_rfqs_status",
        ),
        sa.CheckConstraint(
            "(status = 'awarded') = (awarded_order_id IS NOT NULL AND awarded_at IS NOT NULL)",
            name="ck_purchase_rfqs_status_award",
        ),
        sa.CheckConstraint(
            "(status IN ('draft', 'sent', 'cancelled')) = (awarded_order_id IS NULL)",
            name="ck_purchase_rfqs_status_not_awarded",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_rfqs_id_tenant"),
        # M1 prerequisite: the referenced-column list of the PO provenance FK
        # needs a UNIQUE constraint matching (id, vendor_party_id, tenant_id).
        sa.UniqueConstraint(
            "id",
            "vendor_party_id",
            "tenant_id",
            name="uq_purchase_rfqs_id_vendor_tenant",
        ),
    )
    op.create_index("ix_purchase_rfqs_tenant_status", "purchase_rfqs", ["tenant_id", "status"])
    op.create_index(
        "ix_purchase_rfqs_tenant_vendor", "purchase_rfqs", ["tenant_id", "vendor_party_id"]
    )

    # --- purchase_rfq_lines ----------------------------------------------------------
    op.create_table(
        "purchase_rfq_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("rfq_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(100), nullable=False),
        sa.Column("unit_of_measure", sa.String(50), nullable=False),
        sa.Column("quantity", sa.Numeric(20, 6), nullable=False),
        sa.Column("target_price", sa.Numeric(20, 6), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("quantity > 0", name="ck_purchase_rfq_lines_quantity_positive"),
        sa.CheckConstraint(
            "target_price IS NULL OR target_price > 0",
            name="ck_purchase_rfq_lines_price_positive",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_rfq_lines_id_tenant"),
    )
    op.create_index("ix_purchase_rfq_lines_rfq", "purchase_rfq_lines", ["rfq_id"])

    # --- purchase_orders -----------------------------------------------------------------
    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("vendor_party_id", sa.Uuid(), nullable=False),
        sa.Column("rfq_id", sa.Uuid(), nullable=True),
        sa.Column(
            "rfq_vendor_party_id", sa.Uuid(), nullable=True
        ),  # M1: the RFQ's own vendor, set iff rfq_id is (CHECK-paired)
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("po_number", sa.String(80), nullable=True),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('open', 'confirmed', 'cancelled')",
            name="ck_purchase_orders_status",
        ),
        sa.CheckConstraint(
            "(status = 'confirmed') = (confirmed_at IS NOT NULL)",
            name="ck_purchase_orders_status_confirmed_at",
        ),
        sa.CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)",
            name="ck_purchase_orders_status_cancelled_at",
        ),
        sa.CheckConstraint(
            "(status IN ('open', 'cancelled')) = (confirmed_at IS NULL)",
            name="ck_purchase_orders_status_confirmed_at_pair",
        ),
        sa.CheckConstraint(
            "company_id IS NOT NULL",
            name="ck_purchase_orders_company_present",
        ),
        # M1: awarded orders carry the RFQ's OWN vendor (CHECK-paired so the
        # provenance column exists exactly when rfq_id does). The composite FK
        # from (rfq_id, rfq_vendor_party_id, tenant_id) to the RFQ makes a
        # PO row pointing at RFQ(X) while claiming vendor Y structurally
        # impossible — even for the migrator — because the FK can only match
        # the RFQ whose (id, vendor_party_id) pair equals the inserted pair.
        sa.CheckConstraint(
            "(rfq_id IS NULL) = (rfq_vendor_party_id IS NULL)",
            name="ck_purchase_orders_rfq_vendor_pair",
        ),
        # REQA hardening: the live vendor column itself must agree with the
        # provenance copy on awarded orders. The composite FK below locks the
        # (rfq_id, rfq_vendor_party_id, tenant_id) triple against its RFQ, but
        # a privileged row-level UPDATE of vendor_party_id alone would leave
        # PO.vendor ≠ RFQ.vendor with every constraint satisfied. This
        # same-row CHECK closes that drift vector declaratively (no trigger).
        sa.CheckConstraint(
            "rfq_id IS NULL OR vendor_party_id = rfq_vendor_party_id",
            name="ck_purchase_orders_vendor_matches_rfq_vendor",
        ),
        # M3: an RFQ may reference AT MOST one purchase order. A plain UNIQUE
        # (rfq_id) would not be enough if rfq_id were non-unique NULL-multiple;
        # PostgreSQL treats NULLs as distinct, so a PARTIAL unique index over
        # the non-null award references gives exactly "at most one PO per RFQ"
        # (null rfq_id = standalone order, unconstrained).
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_orders_id_tenant"),
    )
    op.create_index("ix_purchase_orders_tenant_status", "purchase_orders", ["tenant_id", "status"])
    op.create_index("ix_purchase_orders_number", "purchase_orders", ["tenant_id", "po_number"])
    # M3 backstop: at most one PO per awarded RFQ (NULLs = standalone orders,
    # which are unconstrained — PostgreSQL b-tree UNIQUE treats NULLs as
    # distinct, so the partial form is the exact "one PO per RFQ" predicate).
    op.create_index(
        "uq_purchase_orders_rfq_award",
        "purchase_orders",
        ["rfq_id"],
        unique=True,
        postgresql_where=sa.text("rfq_id IS NOT NULL"),
    )

    # --- purchase_order_lines ------------------------------------------------------------
    op.create_table(
        "purchase_order_lines",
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
        sa.CheckConstraint("quantity > 0", name="ck_purchase_order_lines_quantity_positive"),
        sa.CheckConstraint("unit_price > 0", name="ck_purchase_order_lines_price_positive"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_purchase_order_lines_id_tenant"),
    )
    op.create_index("ix_purchase_order_lines_order", "purchase_order_lines", ["order_id"])

    # --- composite tenant-scoped foreign keys (ADR-0020 §2) ---------------------------
    op.create_foreign_key(
        "fk_purchase_vendors_party",
        "purchase_vendors",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_purchase_vendors_owner",
        "purchase_vendors",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_purchase_vendors_tenant_party",
        "purchase_vendors",
        ["tenant_id", "party_id"],
    )
    op.create_foreign_key(
        "fk_purchase_rfqs_vendor_party",
        "purchase_rfqs",
        "parties",
        ["vendor_party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_purchase_rfqs_owner",
        "purchase_rfqs",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_purchase_rfqs_awarded_order",
        "purchase_rfqs",
        "purchase_orders",
        ["awarded_order_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_purchase_rfq_lines_rfq",
        "purchase_rfq_lines",
        "purchase_rfqs",
        ["rfq_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_purchase_orders_vendor_party",
        "purchase_orders",
        "parties",
        ["vendor_party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    # M1 provenance backstop: the order's (rfq_id, rfq_vendor_party_id,
    # tenant_id) must match the RFQ's (id, vendor_party_id, tenant_id) —
    # an order pointing at RFQ(X) while claiming vendor Y violates the FK.
    op.create_foreign_key(
        "fk_purchase_orders_rfq",
        "purchase_orders",
        "purchase_rfqs",
        ["rfq_id", "rfq_vendor_party_id", "tenant_id"],
        ["id", "vendor_party_id", "tenant_id"],
        ondelete="RESTRICT",
    )
    # The RFQ's vendor reference itself stays composite-FK'd (identity layer).
    op.create_foreign_key(
        "fk_purchase_orders_rfq_vendor",
        "purchase_orders",
        "parties",
        ["rfq_vendor_party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_purchase_orders_company",
        "purchase_orders",
        "companies",
        ["company_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_purchase_orders_owner",
        "purchase_orders",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_purchase_order_lines_order",
        "purchase_order_lines",
        "purchase_orders",
        ["order_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )

    # ==========================================================================
    # RLS: enabled AND forced, fail-closed predicate identical to Phase 1-4.
    # ==========================================================================
    for table in PURCHASE_TABLES:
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

    # Runtime role: DML only on the Purchase tables (no DDL, no bypass).
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(PURCHASE_TABLES)} TO corebase_app"
    )


def downgrade() -> None:
    # Forward-only discipline (§41): the chain never destroys schema objects
    # or tenant data on downgrade.
    raise NotImplementedError("Phase 5 chain is forward-only (§41)")
