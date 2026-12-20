"""Faza 0 security hardening, composite FKs, missing indexes, and finance schema fixes.

Revision ID: 20261221_0010
Revises: 20261220_0009
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261221_0010"
down_revision: str | Sequence[str] | None = "20261220_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. P0-SEC-3: Least-privilege revocations on alembic_version & tenants
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corebase_app') THEN
                REVOKE INSERT, UPDATE, DELETE ON TABLE alembic_version FROM corebase_app;
                REVOKE INSERT ON TABLE tenants FROM corebase_app;
            END IF;
        END
        $$;
        """
    )

    # 2. P0-SEC-3: Composite tenant-scoped FK on edu_student_documents -> core_attachments
    op.create_unique_constraint(
        "uq_core_attachments_tenant_id", "core_attachments", ["tenant_id", "id"]
    )
    op.drop_constraint(
        "fk_edu_student_docs_attachment", "edu_student_documents", type_="foreignkey"
    )
    op.execute(
        """
        ALTER TABLE edu_student_documents
        ADD CONSTRAINT fk_edu_student_docs_attachment
        FOREIGN KEY (tenant_id, attachment_id)
        REFERENCES core_attachments (tenant_id, id)
        ON DELETE SET NULL (attachment_id);
        """
    )

    # 3. P0-SEC-3: Case-insensitive user email unique index + missing lookup/expiry indexes
    op.execute(
        "CREATE UNIQUE INDEX uq_users_tenant_lower_email ON users (tenant_id, lower(email));"
    )
    op.execute("CREATE INDEX ix_users_lower_email ON users (lower(email));")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_role_assignments_unique ON role_assignments (
            tenant_id,
            user_id,
            role_id,
            scope_type,
            COALESCE(scope_id, '00000000-0000-0000-0000-000000000000'::uuid)
        );
        """
    )
    op.create_index(
        "ix_approvals_company_status", "approvals", ["tenant_id", "company_id", "status"]
    )
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])

    # 4. P0-SEC-6: Outbox last_error column for failure telemetry
    op.add_column("outbox_events", sa.Column("last_error", sa.Text(), nullable=True))

    # 5. P0-FIN-5: Company configurable four-eyes SoD & PurchaseBill e-Qaimə number
    op.add_column(
        "companies",
        sa.Column(
            "require_four_eyes",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column(
        "purchase_bills",
        sa.Column("eqaime_number", sa.String(length=64), nullable=True),
    )

    # Replace static four-eyes CHECK with company-aware PostgreSQL trigger so 1-accountant
    # companies with require_four_eyes=false can post while require_four_eyes=true enforces SoD
    # at the database level.
    op.drop_constraint("ck_acct_je_distinct_poster", "acct_journal_entries", type_="check")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION acct_enforce_four_eyes()
        RETURNS TRIGGER AS $$
        DECLARE
            v_req BOOLEAN;
        BEGIN
            IF NEW.status = 'posted'
               AND NEW.reversed_entry_id IS NULL
               AND NEW.posted_by = NEW.created_by THEN
                SELECT require_four_eyes INTO v_req
                FROM companies
                WHERE tenant_id = NEW.tenant_id AND id = NEW.company_id;
                IF COALESCE(v_req, true) THEN
                    RAISE EXCEPTION
                        'Four-eyes SoD violation: a separate reviewer must post this entry.';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_acct_je_four_eyes
        BEFORE INSERT OR UPDATE ON acct_journal_entries
        FOR EACH ROW EXECUTE FUNCTION acct_enforce_four_eyes();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_acct_je_four_eyes ON acct_journal_entries;")
    op.execute("DROP FUNCTION IF EXISTS acct_enforce_four_eyes();")
    op.create_check_constraint(
        "ck_acct_je_distinct_poster",
        "acct_journal_entries",
        "posted_by IS NULL OR posted_by <> created_by OR reversed_entry_id IS NOT NULL",
    )

    op.drop_column("purchase_bills", "eqaime_number")
    op.drop_column("companies", "require_four_eyes")
    op.drop_column("outbox_events", "last_error")

    op.drop_index("ix_sessions_expires_at", table_name="sessions")
    op.drop_index("ix_approvals_company_status", table_name="approvals")
    op.execute("DROP INDEX IF EXISTS uq_role_assignments_unique;")
    op.execute("DROP INDEX IF EXISTS ix_users_lower_email;")
    op.execute("DROP INDEX IF EXISTS uq_users_tenant_lower_email;")

    op.drop_constraint(
        "fk_edu_student_docs_attachment", "edu_student_documents", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_edu_student_docs_attachment",
        "edu_student_documents",
        "core_attachments",
        ["attachment_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("uq_core_attachments_tenant_id", "core_attachments", type_="unique")

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corebase_app') THEN
                GRANT INSERT ON TABLE tenants TO corebase_app;
                GRANT INSERT, UPDATE, DELETE ON TABLE alembic_version TO corebase_app;
            END IF;
        END
        $$;
        """
    )
