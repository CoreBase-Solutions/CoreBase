"""Phase 2 Business Foundation: parties, roles, identifiers, relationships,
contact points, addresses, number series, units of measure, conversions.

Revision ID: 0006_phase2_business_foundation
Revises: 0005_csrf_and_jobs_scope
Create Date: 2026-09-23

ADR-0019/0020/0021; Phase 2 directive §6:

- every table is tenant-owned: ``tenant_id uuid NOT NULL`` + RLS ENABLED and
  FORCED with the same fail-closed predicate as Phase 1 (missing/invalid
  ``corebase.tenant_id`` yields zero rows and blocks writes);
- tenant-safe relational integrity (ADR-0020): children reference parents via
  COMPOSITE foreign keys ``(parent_id, tenant_id) → parent (id, tenant_id)``
  so cross-tenant references are structurally impossible — independent of
  RLS, roles, and application code;
- the Phase 1 parent (``companies``) gains an additive
  ``UNIQUE (id, tenant_id)`` - migrations 0001-0005 are not modified;
- the runtime role gets DML only; the migrator stays the single DDL path;
- the DDL mirrors ``corebase_business_foundation.models`` exactly (same
  names, types, nullability, constraints, indexes, FKs).

Temporal columns are ``timestamptz`` (ARCHITECTURE.md §19.1) — deliberately
stricter than the Phase 1 tables, which stay untouched (forward-only chain).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_phase2_business_foundation"
down_revision: str | None = "0005_csrf_and_jobs_scope"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOUNDATION_TABLES = (
    "parties",
    "party_roles",
    "party_identifiers",
    "party_relationships",
    "contact_points",
    "party_addresses",
    "number_series",
    "units_of_measure",
    "unit_conversions",
)


def upgrade() -> None:
    # --- parties (identity, not role — ADR-0021) -----------------------------
    op.create_table(
        "parties",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_kind", sa.String(20), nullable=False),
        sa.Column("person_name", sa.String(300), nullable=True),
        sa.Column("org_name", sa.String(300), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "(party_kind = 'person' AND person_name IS NOT NULL AND org_name IS NULL) "
            "OR (party_kind = 'organization' AND org_name IS NOT NULL AND person_name IS NULL)",
            name="ck_parties_kind_exactly_one_name",
        ),
        sa.CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_parties_deactivate_after_create",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_parties_id_tenant"),
    )

    # --- party roles (extensible DATA vocabulary) -----------------------------
    op.create_table(
        "party_roles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(100), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "party_id", "tenant_id", "role", name="uq_party_roles_party_tenant_role"
        ),
    )
    op.create_index("ix_party_roles_tenant_party", "party_roles", ["tenant_id", "party_id"])

    # --- party identifiers -----------------------------------------------------
    op.create_table(
        "party_identifiers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("id_type", sa.String(50), nullable=False),
        sa.Column("value", sa.String(200), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "id_type", "value", name="uq_party_identifiers_tenant_type_value"
        ),
    )
    op.create_index(
        "ix_party_identifiers_tenant_party", "party_identifiers", ["tenant_id", "party_id"]
    )

    # --- party relationships (two composite FK ends) ---------------------------
    op.create_table(
        "party_relationships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("from_party_id", sa.Uuid(), nullable=False),
        sa.Column("to_party_id", sa.Uuid(), nullable=False),
        sa.Column("relationship_type", sa.String(100), nullable=False),
        sa.Column(
            "valid_from", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="ck_party_relationships_interval",
        ),
    )
    op.create_index(
        "ix_party_relationships_tenant_from", "party_relationships", ["tenant_id", "from_party_id"]
    )
    op.create_index(
        "ix_party_relationships_tenant_to", "party_relationships", ["tenant_id", "to_party_id"]
    )

    # --- contact points ----------------------------------------------------------
    op.create_table(
        "contact_points",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("value", sa.String(320), nullable=False),
        sa.Column("purpose", sa.String(100), nullable=False, server_default="default"),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('email', 'phone', 'web', 'other')", name="ck_contact_points_kind"
        ),
    )
    op.create_index("ix_contact_points_tenant_party", "contact_points", ["tenant_id", "party_id"])

    # --- party addresses (neutral structure; country_code is INERT text) --------
    op.create_table(
        "party_addresses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("lines", postgresql.JSONB(), nullable=False),
        sa.Column("postal_code", sa.String(20), nullable=True),
        sa.Column("locality", sa.String(200), nullable=True),
        sa.Column("region", sa.String(200), nullable=True),
        sa.Column("country_code", sa.CHAR(2), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_party_addresses_id_tenant"),
    )
    op.create_index("ix_party_addresses_tenant_party", "party_addresses", ["tenant_id", "party_id"])

    # --- number series (allocation state; scope uniqueness) ----------------------
    op.create_table(
        "number_series",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("doc_type", sa.String(100), nullable=False),
        sa.Column("prefix", sa.String(20), nullable=False, server_default=""),
        sa.Column("year_scope", sa.Integer(), nullable=True),
        sa.Column("counter", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("tenant_id", "company_id", "doc_type", name="uq_number_series_scope"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_number_series_id_tenant"),
        sa.CheckConstraint("counter >= 0", name="ck_number_series_counter_nonneg"),
    )
    op.create_index("ix_number_series_tenant_company", "number_series", ["tenant_id", "company_id"])

    # --- units of measure (open dimension vocabulary) -----------------------------
    op.create_table(
        "units_of_measure",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("dimension", sa.String(50), nullable=False),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("tenant_id", "code", name="uq_units_of_measure_tenant_code"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_units_of_measure_id_tenant"),
    )

    # --- unit conversions (exact NUMERIC(20,10) factors — INV-09) ------------------
    op.create_table(
        "unit_conversions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("from_unit_id", sa.Uuid(), nullable=False),
        sa.Column("to_unit_id", sa.Uuid(), nullable=False),
        sa.Column("factor", sa.Numeric(20, 10), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("factor > 0", name="ck_unit_conversions_factor_positive"),
        sa.UniqueConstraint(
            "tenant_id", "from_unit_id", "to_unit_id", name="uq_unit_conversions_edge"
        ),
    )
    op.create_index(
        "ix_unit_conversions_tenant_from", "unit_conversions", ["tenant_id", "from_unit_id"]
    )
    op.create_index(
        "ix_unit_conversions_tenant_to", "unit_conversions", ["tenant_id", "to_unit_id"]
    )

    # ==========================================================================
    # ADR-0020 — composite tenant-scoped foreign keys. Each constraint makes
    # cross-tenant references STRUCTURALLY impossible, independent of RLS.
    # ==========================================================================
    op.create_foreign_key(
        "fk_party_roles_party",
        "party_roles",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_party_identifiers_party",
        "party_identifiers",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_party_relationships_from_party",
        "party_relationships",
        "parties",
        ["from_party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_party_relationships_to_party",
        "party_relationships",
        "parties",
        ["to_party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_contact_points_party",
        "contact_points",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_party_addresses_party",
        "party_addresses",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    # Phase 1 parent: additive UNIQUE (id, tenant_id) - 0001-0005 untouched.
    op.create_unique_constraint("uq_companies_id_tenant", "companies", ["id", "tenant_id"])
    op.create_foreign_key(
        "fk_number_series_company",
        "number_series",
        "companies",
        ["company_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_unit_conversions_from_unit",
        "unit_conversions",
        "units_of_measure",
        ["from_unit_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_unit_conversions_to_unit",
        "unit_conversions",
        "units_of_measure",
        ["to_unit_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )

    # ==========================================================================
    # RLS: enabled AND forced on every foundation table, fail-closed predicate
    # identical to Phase 1 (missing/invalid context → zero rows, writes blocked).
    # ==========================================================================
    for table in FOUNDATION_TABLES:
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

    # Runtime role: DML only on the foundation tables (no DDL, no bypass).
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(FOUNDATION_TABLES)} TO corebase_app"
    )


def downgrade() -> None:
    # Forward-only discipline (§41): the chain never destroys schema objects
    # or tenant data on downgrade.
    raise NotImplementedError("Phase 2 chain is forward-only (§41)")
