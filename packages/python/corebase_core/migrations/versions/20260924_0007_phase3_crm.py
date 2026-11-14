"""Phase 3 CRM: contacts, leads, deals, activities — §30 "2 — CRM".

Revision ID: 0007_phase3_crm
Revises: 0006_phase2_business_foundation
Create Date: 2026-09-24

ADR-0004 (module pattern), ADR-0019/0020/0021, ARCHITECTURE §30:

- four tenant-owned CRM tables; every row belongs to exactly one tenant;
- COMPOSITE tenant-scoped foreign keys per ADR-0020: children reference
  parents via (parent_id, tenant_id) → (id, tenant_id), so cross-tenant
  references are structurally impossible even for the migrator. Phase 1
  parents (``users``) gain an additive UNIQUE (id, tenant_id) — migrations
  0001-0006 are not modified;
- activities use the bounded polymorphic-subject pattern ADR-0020 §5 allows:
  subject_type is CHECK-constrained to THIS module's aggregates, a second
  CHECK forces subject_type to agree with EXACTLY ONE non-null subject
  column (``ck_crm_activities_subject_binding``), and each subject carries
  its own composite FK — no open polymorphism;
- RLS enabled AND forced with the same fail-closed predicate as Phase 1/2
  (missing/invalid ``corebase.tenant_id`` yields zero rows and blocks writes);
- the runtime role gets DML only; the migrator stays the single DDL path;
- the DDL mirrors ``corebase_crm.models`` exactly;
- forward-only: downgrade raises (chain discipline §41).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_phase3_crm"
down_revision: str | None = "0006_phase2_business_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CRM_TABLES = (
    "crm_contacts",
    "crm_leads",
    "crm_deals",
    "crm_activities",
)


def upgrade() -> None:
    # --- additive uniqueness on Phase 1 parents (composite-FK targets) --------
    # Guarded for repeated/pre-provisioned environments, mirroring 0006's
    # posture: the constraint ADDS integrity, never destroys data. 0001-0006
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

    # --- crm_contacts ----------------------------------------------------------
    op.create_table(
        "crm_contacts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("display_name", sa.String(300), nullable=False),
        sa.Column("account_party_id", sa.Uuid(), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_crm_contacts_deactivate_after_create",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_crm_contacts_id_tenant"),
    )
    op.create_index("ix_crm_contacts_tenant_party", "crm_contacts", ["tenant_id", "party_id"])
    op.create_index("ix_crm_contacts_tenant_owner", "crm_contacts", ["tenant_id", "owner_user_id"])

    # --- crm_leads ---------------------------------------------------------------
    op.create_table(
        "crm_leads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("display_name", sa.String(300), nullable=False),
        sa.Column("source", sa.String(100), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("qualified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disqualified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('open', 'qualified', 'disqualified')",
            name="ck_crm_leads_status",
        ),
        sa.CheckConstraint(
            "(status = 'open') = (qualified_at IS NULL AND disqualified_at IS NULL)",
            name="ck_crm_leads_status_timestamps",
        ),
        sa.CheckConstraint(
            "qualified_at IS NULL OR disqualified_at IS NULL",
            name="ck_crm_leads_terminal_exclusive",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_crm_leads_id_tenant"),
    )
    op.create_index("ix_crm_leads_tenant_status", "crm_leads", ["tenant_id", "status"])
    op.create_index("ix_crm_leads_tenant_party", "crm_leads", ["tenant_id", "party_id"])

    # --- crm_deals -----------------------------------------------------------------
    op.create_table(
        "crm_deals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("stage", sa.String(50), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("expected_value", sa.Numeric(20, 6), nullable=True),
        sa.Column("currency", sa.CHAR(3), nullable=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('open', 'won', 'lost')",
            name="ck_crm_deals_status",
        ),
        sa.CheckConstraint(
            "(status = 'open') = (closed_at IS NULL)",
            name="ck_crm_deals_status_closed_at",
        ),
        sa.CheckConstraint(
            "expected_value IS NULL OR expected_value > 0",
            name="ck_crm_deals_value_positive",
        ),
        sa.CheckConstraint(
            "(expected_value IS NULL) = (currency IS NULL)",
            name="ck_crm_deals_value_currency_paired",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_crm_deals_id_tenant"),
    )
    op.create_index("ix_crm_deals_tenant_party", "crm_deals", ["tenant_id", "party_id"])
    op.create_index("ix_crm_deals_tenant_stage", "crm_deals", ["tenant_id", "stage"])
    op.create_index("ix_crm_deals_tenant_status", "crm_deals", ["tenant_id", "status"])

    # --- crm_activities ---------------------------------------------------------------
    op.create_table(
        "crm_activities",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("subject_type", sa.String(10), nullable=False),
        sa.Column("subject_deal_id", sa.Uuid(), nullable=True),
        sa.Column("subject_contact_id", sa.Uuid(), nullable=True),
        sa.Column("subject_lead_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("subject_title", sa.String(300), nullable=False),
        sa.Column("body", sa.String(5000), nullable=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "subject_type IN ('deal', 'contact', 'lead')",
            name="ck_crm_activities_subject_type",
        ),
        sa.CheckConstraint(
            # Bounded polymorphic-subject integrity (ADR-0020 §5), enforced
            # STRUCTURALLY (M-3): subject_type must AGREE with exactly one
            # non-null subject column — interpretation consistency, not just
            # "any one column set". Each branch implies the other two columns
            # are NULL, so this also rejects all-NULL and multi-subject rows,
            # independent of RLS and application code.
            "(subject_type = 'deal' AND subject_deal_id IS NOT NULL"
            " AND subject_contact_id IS NULL AND subject_lead_id IS NULL)"
            " OR (subject_type = 'contact' AND subject_contact_id IS NOT NULL"
            " AND subject_deal_id IS NULL AND subject_lead_id IS NULL)"
            " OR (subject_type = 'lead' AND subject_lead_id IS NOT NULL"
            " AND subject_deal_id IS NULL AND subject_contact_id IS NULL)",
            name="ck_crm_activities_subject_binding",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_crm_activities_id_tenant"),
    )
    op.create_index(
        "ix_crm_activities_tenant_deal", "crm_activities", ["tenant_id", "subject_deal_id"]
    )
    op.create_index(
        "ix_crm_activities_tenant_contact", "crm_activities", ["tenant_id", "subject_contact_id"]
    )
    op.create_index(
        "ix_crm_activities_tenant_lead", "crm_activities", ["tenant_id", "subject_lead_id"]
    )

    # ==========================================================================
    # ADR-0020 — composite tenant-scoped foreign keys. Cross-tenant references
    # are STRUCTURALLY impossible, independent of RLS and application code.
    # ==========================================================================
    op.create_foreign_key(
        "fk_crm_contacts_party",
        "crm_contacts",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_contacts_account_party",
        "crm_contacts",
        "parties",
        ["account_party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_contacts_owner",
        "crm_contacts",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_leads_party",
        "crm_leads",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_leads_contact",
        "crm_leads",
        "crm_contacts",
        ["contact_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_leads_owner",
        "crm_leads",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_deals_party",
        "crm_deals",
        "parties",
        ["party_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_deals_lead",
        "crm_deals",
        "crm_leads",
        ["lead_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_deals_owner",
        "crm_deals",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_activities_deal",
        "crm_activities",
        "crm_deals",
        ["subject_deal_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_activities_contact",
        "crm_activities",
        "crm_contacts",
        ["subject_contact_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_activities_lead",
        "crm_activities",
        "crm_leads",
        ["subject_lead_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_crm_activities_owner",
        "crm_activities",
        "users",
        ["owner_user_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )

    # ==========================================================================
    # RLS: enabled AND forced, fail-closed predicate identical to Phase 1/2.
    # ==========================================================================
    for table in CRM_TABLES:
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

    # Runtime role: DML only on the CRM tables (no DDL, no bypass).
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(CRM_TABLES)} TO corebase_app")


def downgrade() -> None:
    # Forward-only discipline (§41): the chain never destroys schema objects
    # or tenant data on downgrade.
    raise NotImplementedError("Phase 3 chain is forward-only (§41)")
