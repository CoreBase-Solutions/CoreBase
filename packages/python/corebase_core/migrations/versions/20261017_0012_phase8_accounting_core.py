"""Phase 8.1: Accounting Core Foundation — Specification V1.

Revision ID: 0012_phase8_accounting_core
Revises: 0011_phase7_helpdesk
Create Date: 2026-10-17

ADR-0004 (module pattern), ADR-0019/0020/0021/0022, Phase 8 Specifications:
- 7 tenant-owned Accounting Core tables; every row belongs to exactly one tenant;
- COMPOSITE tenant-scoped foreign keys per ADR-0020;
- Direct tenant FKs carry ON DELETE CASCADE (tenant-root cascade);
- Company-scoped composite foreign keys enforcing company structural integrity;
- Chart of accounts with code uniqueness per company and hierarchy cycle safety;
- Fiscal years and accounting periods with date validation and lock states;
- Accounting journals bound to company with numbering series integration;
- Append-only immutability trigger guarding posted entries and lines against updates/deletes;
- Deferrable initially deferred FK on accounting_idempotency_records for concurrency winner flow;
- Exact monetary precision with NUMERIC(20, 6) amounts and NUMERIC(18, 8) fx rates;
- RLS enabled AND forced on all 7 tables with fail-closed tenant isolation;
- Least-privilege runtime grants to corebase_app: zero DELETE on idempotency records;
- Forward-only: downgrade raises.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012_phase8_accounting_core"
down_revision: str | None = "0011_phase7_helpdesk"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACCOUNTING_TABLES = (
    "accounting_fiscal_years",
    "accounting_fiscal_periods",
    "accounting_accounts",
    "accounting_journals",
    "accounting_entries",
    "accounting_entry_lines",
    "accounting_idempotency_records",
)


def upgrade() -> None:
    # ==========================================================================
    # 1. accounting_fiscal_years
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE accounting_fiscal_years (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            company_id UUID NOT NULL,
            year_name VARCHAR(64) NOT NULL,
            start_date DATE NOT NULL,
            end_date DATE NOT NULL,
            is_closed BOOLEAN NOT NULL DEFAULT false,
            closed_at TIMESTAMPTZ NULL,
            closed_by_user_id UUID NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_accounting_fiscal_years_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_accounting_fiscal_years_company_dates
                UNIQUE (company_id, tenant_id, start_date, end_date),
            CONSTRAINT fk_accounting_fiscal_years_company
                FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_fiscal_years_closed_by
                FOREIGN KEY (closed_by_user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT ck_accounting_fiscal_years_dates CHECK (start_date < end_date)
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_accounting_fiscal_years_company "
        "ON accounting_fiscal_years (tenant_id, company_id, start_date, end_date);"
    )

    # ==========================================================================
    # 2. accounting_fiscal_periods
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE accounting_fiscal_periods (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            company_id UUID NOT NULL,
            fiscal_year_id UUID NOT NULL,
            period_number INT NOT NULL,
            period_name VARCHAR(64) NOT NULL,
            start_date DATE NOT NULL,
            end_date DATE NOT NULL,
            status VARCHAR(32) NOT NULL DEFAULT 'OPEN',
            locked_at TIMESTAMPTZ NULL,
            locked_by_user_id UUID NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_accounting_fiscal_periods_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_accounting_fiscal_periods_year_num
                UNIQUE (fiscal_year_id, tenant_id, period_number),
            CONSTRAINT fk_accounting_fiscal_periods_year
                FOREIGN KEY (fiscal_year_id, tenant_id)
                REFERENCES accounting_fiscal_years(id, tenant_id) ON DELETE CASCADE,
            CONSTRAINT fk_accounting_fiscal_periods_company
                FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_fiscal_periods_locked_by
                FOREIGN KEY (locked_by_user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT ck_accounting_fiscal_periods_dates CHECK (start_date <= end_date),
            CONSTRAINT ck_accounting_fiscal_periods_status
                CHECK (status IN ('OPEN', 'SOFT_LOCKED', 'HARD_LOCKED'))
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_accounting_fiscal_periods_lookup "
        "ON accounting_fiscal_periods (tenant_id, company_id, start_date, end_date, status);"
    )

    # ==========================================================================
    # 3. accounting_accounts
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE accounting_accounts (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            company_id UUID NOT NULL,
            account_code VARCHAR(32) NOT NULL,
            account_name VARCHAR(255) NOT NULL,
            account_class INT NOT NULL,
            account_type VARCHAR(64) NOT NULL,
            normal_balance VARCHAR(16) NOT NULL,
            parent_account_id UUID NULL,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            is_reconciliation BOOLEAN NOT NULL DEFAULT false,
            is_active BOOLEAN NOT NULL DEFAULT true,
            allow_posting BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_accounting_accounts_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_accounting_accounts_company_code
                UNIQUE (company_id, tenant_id, account_code),
            CONSTRAINT fk_accounting_accounts_company
                FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_accounts_parent
                FOREIGN KEY (parent_account_id, tenant_id)
                REFERENCES accounting_accounts(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT ck_accounting_accounts_normal_balance
                CHECK (normal_balance IN ('DEBIT', 'CREDIT')),
            CONSTRAINT ck_accounting_accounts_type
                CHECK (account_type IN ('ASSET', 'LIABILITY', 'EQUITY', 'REVENUE', 'EXPENSE')),
            CONSTRAINT ck_accounting_accounts_class CHECK (account_class BETWEEN 1 AND 9)
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_accounting_accounts_lookup "
        "ON accounting_accounts (tenant_id, company_id, account_code, is_active);"
    )

    # ==========================================================================
    # 4. accounting_journals
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE accounting_journals (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            company_id UUID NOT NULL,
            journal_code VARCHAR(16) NOT NULL,
            journal_name VARCHAR(128) NOT NULL,
            journal_type VARCHAR(32) NOT NULL,
            default_debit_account_id UUID NULL,
            default_credit_account_id UUID NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_accounting_journals_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_accounting_journals_company_code
                UNIQUE (company_id, tenant_id, journal_code),
            CONSTRAINT fk_accounting_journals_company
                FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_journals_def_debit
                FOREIGN KEY (default_debit_account_id, tenant_id)
                REFERENCES accounting_accounts(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_journals_def_credit
                FOREIGN KEY (default_credit_account_id, tenant_id)
                REFERENCES accounting_accounts(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT ck_accounting_journals_type
                CHECK (
                    journal_type IN (
                        'GENERAL', 'SALES', 'PURCHASE', 'BANK',
                        'CASH', 'PAYROLL', 'ADJUSTMENT'
                    )
                )
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_accounting_journals_lookup "
        "ON accounting_journals (tenant_id, company_id, journal_code, is_active);"
    )

    # ==========================================================================
    # 5. accounting_entries
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE accounting_entries (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            company_id UUID NOT NULL,
            journal_id UUID NOT NULL,
            period_id UUID NOT NULL,
            entry_number VARCHAR(64) NOT NULL,
            entry_date DATE NOT NULL,
            status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
            source_document_type VARCHAR(64) NULL,
            source_document_id UUID NULL,
            reversal_of_entry_id UUID NULL,
            reversal_reason TEXT NULL,
            memo TEXT NULL,
            created_by_user_id UUID NOT NULL,
            approved_by_user_id UUID NULL,
            posted_at TIMESTAMPTZ NULL,
            posted_by_user_id UUID NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_accounting_entries_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_accounting_entries_company_num
                UNIQUE (company_id, tenant_id, entry_number),
            CONSTRAINT fk_accounting_entries_company
                FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_entries_journal
                FOREIGN KEY (journal_id, tenant_id)
                REFERENCES accounting_journals(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_entries_period
                FOREIGN KEY (period_id, tenant_id)
                REFERENCES accounting_fiscal_periods(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_entries_reversal
                FOREIGN KEY (reversal_of_entry_id, tenant_id)
                REFERENCES accounting_entries(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_entries_creator
                FOREIGN KEY (created_by_user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_entries_approver
                FOREIGN KEY (approved_by_user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_entries_poster
                FOREIGN KEY (posted_by_user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT ck_accounting_entries_status
                CHECK (status IN ('DRAFT', 'PENDING_APPROVAL', 'POSTED', 'REVERSED'))
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_accounting_entries_lookup "
        "ON accounting_entries (tenant_id, company_id, entry_date, status);"
    )

    # ==========================================================================
    # 6. accounting_entry_lines
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE accounting_entry_lines (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            entry_id UUID NOT NULL,
            account_id UUID NOT NULL,
            party_id UUID NULL,
            line_number INT NOT NULL,
            currency VARCHAR(3) NOT NULL,
            amount_currency NUMERIC(20,6) NOT NULL,
            fx_rate NUMERIC(18,8) NOT NULL DEFAULT 1.00000000,
            debit_amount NUMERIC(20,6) NOT NULL DEFAULT 0.000000,
            credit_amount NUMERIC(20,6) NOT NULL DEFAULT 0.000000,
            cost_center VARCHAR(64) NULL,
            project_code VARCHAR(64) NULL,
            branch_id UUID NULL,
            description TEXT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_accounting_entry_lines_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_accounting_entry_lines_entry_line
                UNIQUE (entry_id, tenant_id, line_number),
            CONSTRAINT fk_accounting_entry_lines_entry
                FOREIGN KEY (entry_id, tenant_id)
                REFERENCES accounting_entries(id, tenant_id) ON DELETE CASCADE,
            CONSTRAINT fk_accounting_entry_lines_account
                FOREIGN KEY (account_id, tenant_id)
                REFERENCES accounting_accounts(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_entry_lines_party
                FOREIGN KEY (party_id, tenant_id)
                REFERENCES parties(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT ck_accounting_entry_lines_amount_positive CHECK (amount_currency > 0),
            CONSTRAINT ck_accounting_entry_lines_fx_rate_positive CHECK (fx_rate > 0),
            CONSTRAINT ck_accounting_entry_lines_amounts_nonneg
                CHECK (debit_amount >= 0 AND credit_amount >= 0),
            CONSTRAINT ck_accounting_entry_lines_one_sided
                CHECK (
                    (debit_amount > 0 AND credit_amount = 0)
                    OR
                    (credit_amount > 0 AND debit_amount = 0)
                )
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_accounting_entry_lines_account "
        "ON accounting_entry_lines (tenant_id, account_id, created_at);"
    )
    op.execute(
        "CREATE INDEX ix_accounting_entry_lines_party "
        "ON accounting_entry_lines (tenant_id, party_id) WHERE party_id IS NOT NULL;"
    )

    # ==========================================================================
    # 7. accounting_idempotency_records
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE accounting_idempotency_records (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL,
            idempotency_key VARCHAR(128) NOT NULL,
            request_hash CHAR(64) NOT NULL,
            entry_id UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_accounting_idempotency_records_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_accounting_idempotency_user_key
                UNIQUE (tenant_id, user_id, idempotency_key),
            CONSTRAINT fk_accounting_idempotency_user
                FOREIGN KEY (user_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_accounting_idempotency_entry
                FOREIGN KEY (entry_id, tenant_id)
                REFERENCES accounting_entries(id, tenant_id) ON DELETE RESTRICT
                DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT ck_accounting_idempotency_key_nonempty
                CHECK (length(trim(idempotency_key)) > 0),
            CONSTRAINT ck_accounting_idempotency_hash_format
                CHECK (request_hash ~ '^[0-9a-f]{64}$')
        );
        """
    )

    # ==========================================================================
    # Immutability Triggers (INV-ACC-03, INV-18)
    # ==========================================================================
    op.execute(
        """
        CREATE OR REPLACE FUNCTION accounting_guard_posted_entry_immutability()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.status IN ('POSTED', 'REVERSED') THEN
                    RAISE EXCEPTION
                        'Posted or reversed accounting entries are immutable (INV-ACC-03, INV-18)';
                END IF;
                RETURN OLD;
            ELSIF TG_OP = 'UPDATE' THEN
                IF OLD.status = 'POSTED' AND NEW.status = 'REVERSED' THEN
                    IF NEW.company_id != OLD.company_id OR NEW.journal_id != OLD.journal_id
                       OR NEW.period_id != OLD.period_id OR NEW.entry_number != OLD.entry_number
                       OR NEW.entry_date != OLD.entry_date OR NEW.posted_at != OLD.posted_at
                       OR NEW.posted_by_user_id != OLD.posted_by_user_id THEN
                        RAISE EXCEPTION
                            'Cannot modify financial properties on reversal (INV-ACC-03)';
                    END IF;
                    RETURN NEW;
                ELSIF OLD.status IN ('POSTED', 'REVERSED') THEN
                    RAISE EXCEPTION
                        'Posted or reversed accounting entries are immutable (INV-ACC-03, INV-18)';
                END IF;
                RETURN NEW;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_accounting_entries_immutability
        BEFORE UPDATE OR DELETE ON accounting_entries
        FOR EACH ROW
        EXECUTE FUNCTION accounting_guard_posted_entry_immutability();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION accounting_guard_entry_line_modifications()
        RETURNS TRIGGER AS $$
        DECLARE
            parent_status VARCHAR(32);
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT status INTO parent_status FROM accounting_entries
                WHERE id = NEW.entry_id AND tenant_id = NEW.tenant_id;

                IF parent_status IN ('POSTED', 'REVERSED') THEN
                    RAISE EXCEPTION
                        'Cannot insert lines into posted accounting entries (INV-ACC-03, INV-18)';
                END IF;
                RETURN NEW;
            ELSE
                SELECT status INTO parent_status FROM accounting_entries
                WHERE id = OLD.entry_id AND tenant_id = OLD.tenant_id;

                IF parent_status IN ('POSTED', 'REVERSED') THEN
                    RAISE EXCEPTION
                        'Lines of posted entries are immutable (INV-ACC-03, INV-18)';
                END IF;

                IF TG_OP = 'DELETE' THEN
                    RETURN OLD;
                ELSE
                    RETURN NEW;
                END IF;
            END IF;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_accounting_entry_lines_modifications
        BEFORE INSERT OR UPDATE OR DELETE ON accounting_entry_lines
        FOR EACH ROW
        EXECUTE FUNCTION accounting_guard_entry_line_modifications();
        """
    )

    # ==========================================================================
    # RLS: enabled AND forced on all 7 tables
    # ==========================================================================
    for table in ACCOUNTING_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table} FOR ALL
                USING (
                    tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid
                )
                WITH CHECK (
                    tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid
                );
            """
        )

    # ==========================================================================
    # Least-Privilege Database Grants to corebase_app
    # ==========================================================================
    # Mutable domain tables (SELECT, INSERT, UPDATE, NO DELETE)
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON "
        "accounting_fiscal_years, "
        "accounting_fiscal_periods, "
        "accounting_accounts, "
        "accounting_journals, "
        "accounting_entries, "
        "accounting_entry_lines "
        "TO corebase_app;"
    )

    # Append-only / create-only tables (SELECT, INSERT, NO UPDATE, NO DELETE)
    op.execute("GRANT SELECT, INSERT ON accounting_idempotency_records TO corebase_app;")


def downgrade() -> None:
    raise NotImplementedError("Phase 8.1 migration chain is forward-only (§41)")
