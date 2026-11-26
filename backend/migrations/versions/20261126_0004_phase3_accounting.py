"""Phase 3 accounting core schema with forced RLS and DB-enforced immutability.

Revision ID: 20261126_0004
Revises: 20261126_0003
Create Date: 2026-11-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261126_0004"
down_revision: str | Sequence[str] | None = "20261126_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NUMERIC_MONEY = sa.Numeric(20, 6)

PHASE3_TENANT_TABLES: tuple[str, ...] = (
    "acct_accounts",
    "acct_fiscal_periods",
    "acct_journals",
    "acct_journal_entries",
    "acct_journal_lines",
)

PHASE3_PERMISSIONS: tuple[tuple[str, str, str], ...] = (
    ("accounting.setup.read", "accounting", "View chart of accounts, journals, and periods"),
    ("accounting.setup.write", "accounting", "Manage chart of accounts, journals, and periods"),
    ("accounting.entry.read", "accounting", "View journal entries, trial balance, and activity"),
    ("accounting.entry.draft", "accounting", "Create draft journal entries"),
    ("accounting.entry.post", "accounting", "Post draft entries and issue compensating reversals"),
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
    op.create_table(
        "acct_accounts",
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
        sa.Column("account_type", sa.String(24), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_acct_accounts_tenant_id"),
        sa.UniqueConstraint("tenant_id", "company_id", "code", name="uq_acct_accounts_code"),
        sa.CheckConstraint(
            "account_type IN ('asset', 'liability', 'equity', 'revenue', 'expense')",
            name="ck_acct_account_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_acct_accounts_company",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "acct_fiscal_periods",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "company_id", "code", name="uq_acct_period_code"),
        sa.CheckConstraint("end_date >= start_date", name="ck_acct_period_dates"),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_acct_period_status"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_acct_periods_company",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "acct_journals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("journal_type", sa.String(24), nullable=False, server_default="general"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "id", name="uq_acct_journals_tenant_id"),
        sa.UniqueConstraint("tenant_id", "company_id", "code", name="uq_acct_journals_code"),
        sa.CheckConstraint(
            "journal_type IN ('general', 'sales', 'purchase', 'bank', 'cash')",
            name="ck_acct_journal_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_acct_journals_company",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "acct_journal_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("journal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entry_number", sa.String(48), nullable=True),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("reference", sa.String(120), nullable=True),
        sa.Column("memo", sa.Text(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("total_debit", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("total_credit", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("posted_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_entry_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_acct_je_tenant_id"),
        sa.CheckConstraint("status IN ('draft', 'posted')", name="ck_acct_je_status"),
        sa.CheckConstraint("total_debit = total_credit", name="ck_acct_je_balanced"),
        sa.CheckConstraint("total_debit > 0", name="ck_acct_je_positive"),
        sa.CheckConstraint(
            "posted_by IS NULL OR posted_by <> created_by",
            name="ck_acct_je_distinct_poster",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_acct_je_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "journal_id"],
            ["acct_journals.tenant_id", "acct_journals.id"],
            name="fk_acct_je_journal",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["users.tenant_id", "users.id"],
            name="fk_acct_je_creator",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "posted_by"],
            ["users.tenant_id", "users.id"],
            name="fk_acct_je_poster",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reversed_entry_id"],
            ["acct_journal_entries.tenant_id", "acct_journal_entries.id"],
            name="fk_acct_je_reversed",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_acct_je_number",
        "acct_journal_entries",
        ["tenant_id", "company_id", "entry_number"],
        unique=True,
        postgresql_where=sa.text("entry_number IS NOT NULL"),
    )
    op.create_index(
        "uq_acct_je_idempotency",
        "acct_journal_entries",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_acct_je_reversed_once",
        "acct_journal_entries",
        ["tenant_id", "reversed_entry_id"],
        unique=True,
        postgresql_where=sa.text("reversed_entry_id IS NOT NULL"),
    )
    op.create_index(
        "ix_acct_je_company_date",
        "acct_journal_entries",
        ["tenant_id", "company_id", "entry_date"],
    )

    op.create_table(
        "acct_journal_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("entry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("description", sa.String(300), nullable=False, server_default=""),
        sa.Column("debit", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("credit", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.UniqueConstraint("tenant_id", "entry_id", "line_no", name="uq_acct_jl_line_no"),
        sa.CheckConstraint("line_no >= 1", name="ck_acct_jl_line_no_pos"),
        sa.CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)",
            name="ck_acct_jl_one_sided",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "entry_id"],
            ["acct_journal_entries.tenant_id", "acct_journal_entries.id"],
            name="fk_acct_jl_entry",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["acct_accounts.tenant_id", "acct_accounts.id"],
            name="fk_acct_jl_account",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_acct_jl_account",
        "acct_journal_lines",
        ["tenant_id", "account_id"],
    )

    # DB-enforced immutability triggers for posted accounting entries & lines (INV-05)
    op.execute(
        """
        CREATE FUNCTION acct_prevent_posted_entry_mutation()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.status = 'posted' THEN
                RAISE EXCEPTION 'Posted journal entries are immutable; create a reversing entry.';
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER trg_acct_je_immutable
        BEFORE UPDATE OR DELETE ON acct_journal_entries
        FOR EACH ROW
        EXECUTE FUNCTION acct_prevent_posted_entry_mutation();

        CREATE FUNCTION acct_prevent_posted_line_mutation()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            entry_status TEXT;
            target_entry UUID;
        BEGIN
            target_entry := COALESCE(OLD.entry_id, NEW.entry_id);
            SELECT status INTO entry_status
            FROM acct_journal_entries
            WHERE id = target_entry;
            IF entry_status = 'posted' THEN
                RAISE EXCEPTION 'Lines of a posted journal entry are immutable.';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER trg_acct_jl_immutable
        BEFORE INSERT OR UPDATE OR DELETE ON acct_journal_lines
        FOR EACH ROW
        EXECUTE FUNCTION acct_prevent_posted_line_mutation();
        """
    )

    permissions_table = sa.table(
        "permissions",
        sa.column("key", sa.String),
        sa.column("module", sa.String),
        sa.column("description", sa.String),
    )
    op.bulk_insert(
        permissions_table,
        [{"key": k, "module": m, "description": d} for k, m, d in PHASE3_PERMISSIONS],
    )

    for table_name in PHASE3_TENANT_TABLES:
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
    op.execute("DROP TRIGGER IF EXISTS trg_acct_jl_immutable ON acct_journal_lines;")
    op.execute("DROP FUNCTION IF EXISTS acct_prevent_posted_line_mutation();")
    op.execute("DROP TRIGGER IF EXISTS trg_acct_je_immutable ON acct_journal_entries;")
    op.execute("DROP FUNCTION IF EXISTS acct_prevent_posted_entry_mutation();")
    keys = ", ".join(f"'{k}'" for k, _, _ in PHASE3_PERMISSIONS)
    op.execute(f"DELETE FROM permissions WHERE key IN ({keys});")
    for table_name in reversed(PHASE3_TENANT_TABLES):
        op.drop_table(table_name)
