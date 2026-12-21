"""Faza 2: AZ 2026 tax extensions, VAT deposit split, Cashbook, Persisted Banking & Expenses.

Revision ID: 20261221_0013
Revises: 20261221_0012
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "20261221_0013"
down_revision = "20261221_0012"
branch_labels = None
depends_on = None

NEW_TENANT_TABLES = (
    "cash_registers",
    "cash_vouchers",
    "bank_accounts",
    "bank_statements",
    "bank_transactions",
    "expense_advances",
    "expense_items",
)


def upgrade() -> None:
    # 1. AZ 2026 Company tax profile, Invoice e-Qaime lifecycle, Purchase VAT Deposit split
    op.execute(
        """
        ALTER TABLE companies
            ADD COLUMN is_vat_payer BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN voen_type VARCHAR(16) NULL,
            ADD COLUMN accounting_method VARCHAR(16) NOT NULL DEFAULT 'accrual';
        ALTER TABLE companies
            ADD CONSTRAINT ck_companies_voen_type
                CHECK (voen_type IS NULL OR voen_type IN ('legal', 'individual')),
            ADD CONSTRAINT ck_companies_acct_method
                CHECK (accounting_method IN ('cash', 'accrual'));

        ALTER TABLE invoicing_invoices
            ADD COLUMN eqaime_status VARCHAR(24) NOT NULL DEFAULT 'draft';
        ALTER TABLE invoicing_invoices
            ADD CONSTRAINT ck_inv_eqaime_status
                CHECK (eqaime_status IN ('draft', 'xml_exported', 'sent', 'approved', 'rejected', 'adjusted'));

        ALTER TABLE purchase_payments
            ADD COLUMN principal_amount NUMERIC(20, 6) NULL,
            ADD COLUMN vat_deposit_amount NUMERIC(20, 6) NOT NULL DEFAULT 0;
        ALTER TABLE purchase_payments
            ADD CONSTRAINT ck_ppay_vat_dep_non_neg CHECK (vat_deposit_amount >= 0);
        """
    )

    # 2. Cashbook (KMO / KMI & Cashless Settlements Law limit tracking)
    op.execute(
        """
        CREATE TABLE cash_registers (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            code VARCHAR(32) NOT NULL,
            name VARCHAR(200) NOT NULL,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            gl_account_id UUID NULL,
            balance NUMERIC(20, 6) NOT NULL DEFAULT 0,
            monthly_cash_limit NUMERIC(20, 6) NOT NULL DEFAULT 15000,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_cash_reg_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_cash_reg_company_code UNIQUE (tenant_id, company_id, code),
            CONSTRAINT ck_cash_reg_balance_non_neg CHECK (balance >= 0),
            CONSTRAINT fk_cash_reg_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE cash_vouchers (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            register_id UUID NOT NULL,
            voucher_type VARCHAR(8) NOT NULL,
            voucher_number VARCHAR(48) NOT NULL,
            voucher_date DATE NOT NULL,
            party_id UUID NULL,
            counterparty_name VARCHAR(200) NOT NULL,
            person_id_doc VARCHAR(120) NULL,
            basis VARCHAR(500) NOT NULL,
            amount NUMERIC(20, 6) NOT NULL,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            balance_after NUMERIC(20, 6) NOT NULL,
            created_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_cash_vouch_type CHECK (voucher_type IN ('in', 'out')),
            CONSTRAINT ck_cash_vouch_amt_pos CHECK (amount > 0),
            CONSTRAINT uq_cash_vouch_number UNIQUE (tenant_id, company_id, voucher_number),
            CONSTRAINT fk_cash_vouch_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_cash_vouch_register FOREIGN KEY (tenant_id, register_id)
                REFERENCES cash_registers(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_cash_vouch_party FOREIGN KEY (tenant_id, party_id)
                REFERENCES parties(tenant_id, id) ON DELETE SET NULL (party_id)
        );
        CREATE INDEX ix_cash_vouchers_reg_date ON cash_vouchers (tenant_id, register_id, voucher_date DESC);
        """
    )

    # 3. Persisted Bank-Client (Accounts, Statements, Deduplicated Transactions)
    op.execute(
        """
        CREATE TABLE bank_accounts (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            bank_name VARCHAR(150) NOT NULL,
            iban VARCHAR(64) NOT NULL,
            swift VARCHAR(32) NULL,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            gl_account_id UUID NULL,
            current_balance NUMERIC(20, 6) NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_bank_acct_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_bank_acct_company_iban UNIQUE (tenant_id, company_id, iban),
            CONSTRAINT fk_bank_acct_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE bank_statements (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            bank_account_id UUID NOT NULL,
            bank_format VARCHAR(32) NOT NULL DEFAULT 'generic',
            filename VARCHAR(255) NOT NULL,
            statement_date DATE NOT NULL,
            row_count INTEGER NOT NULL DEFAULT 0,
            imported_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_bank_stmt_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT fk_bank_stmt_acct FOREIGN KEY (tenant_id, bank_account_id)
                REFERENCES bank_accounts(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE bank_transactions (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            bank_account_id UUID NOT NULL,
            statement_id UUID NULL,
            tx_date DATE NOT NULL,
            direction VARCHAR(12) NOT NULL,
            amount NUMERIC(20, 6) NOT NULL,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            counterparty VARCHAR(250) NOT NULL DEFAULT '',
            reference VARCHAR(500) NOT NULL DEFAULT '',
            external_hash VARCHAR(64) NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'unmatched',
            reconciled_invoice_id UUID NULL,
            reconciled_bill_id UUID NULL,
            reconciled_at TIMESTAMPTZ NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_bank_tx_dir CHECK (direction IN ('credit', 'debit')),
            CONSTRAINT ck_bank_tx_amt_pos CHECK (amount > 0),
            CONSTRAINT ck_bank_tx_status CHECK (status IN ('unmatched', 'reconciled', 'ignored')),
            CONSTRAINT uq_bank_tx_dedup UNIQUE (tenant_id, bank_account_id, external_hash),
            CONSTRAINT fk_bank_tx_acct FOREIGN KEY (tenant_id, bank_account_id)
                REFERENCES bank_accounts(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_bank_tx_stmt FOREIGN KEY (tenant_id, statement_id)
                REFERENCES bank_statements(tenant_id, id) ON DELETE SET NULL (statement_id)
        );
        CREATE INDEX ix_bank_tx_acct_status ON bank_transactions (tenant_id, bank_account_id, status, tx_date DESC);
        """
    )

    # 4. Expense Advances (244) & Business Trips
    op.execute(
        """
        CREATE TABLE expense_advances (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            reference VARCHAR(48) NOT NULL,
            employee_name VARCHAR(200) NOT NULL,
            employee_party_id UUID NULL,
            advance_type VARCHAR(24) NOT NULL DEFAULT 'advance',
            destination VARCHAR(200) NULL,
            is_foreign BOOLEAN NOT NULL DEFAULT false,
            trip_days INTEGER NOT NULL DEFAULT 0,
            per_diem_rate NUMERIC(20, 6) NOT NULL DEFAULT 0,
            advance_amount NUMERIC(20, 6) NOT NULL DEFAULT 0,
            spent_amount NUMERIC(20, 6) NOT NULL DEFAULT 0,
            balance_due NUMERIC(20, 6) NOT NULL DEFAULT 0,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            status VARCHAR(16) NOT NULL DEFAULT 'draft',
            issue_date DATE NOT NULL,
            notes TEXT NULL,
            created_by UUID NOT NULL,
            approved_by UUID NULL,
            version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_exp_adv_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_exp_adv_ref UNIQUE (tenant_id, company_id, reference),
            CONSTRAINT ck_exp_adv_type CHECK (advance_type IN ('advance', 'business_trip')),
            CONSTRAINT ck_exp_adv_status CHECK (status IN ('draft', 'submitted', 'approved', 'settled', 'rejected')),
            CONSTRAINT fk_exp_adv_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE expense_items (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            advance_id UUID NOT NULL,
            expense_date DATE NOT NULL,
            category VARCHAR(32) NOT NULL DEFAULT 'other',
            description VARCHAR(300) NOT NULL,
            receipt_ref VARCHAR(120) NULL,
            eqaime_number VARCHAR(64) NULL,
            amount NUMERIC(20, 6) NOT NULL,
            tax_deductible BOOLEAN NOT NULL DEFAULT true,
            CONSTRAINT ck_exp_item_amt_pos CHECK (amount > 0),
            CONSTRAINT fk_exp_item_adv FOREIGN KEY (tenant_id, advance_id)
                REFERENCES expense_advances(tenant_id, id) ON DELETE CASCADE
        );
        """
    )

    for tbl in NEW_TENANT_TABLES:
        op.execute(
            f"""
            ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;
            CREATE POLICY tenant_isolation_{tbl} ON {tbl}
                USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {tbl} TO corebase_app;
            """
        )


def downgrade() -> None:
    for tbl in reversed(NEW_TENANT_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {tbl} CASCADE;")

    op.execute(
        """
        ALTER TABLE purchase_payments
            DROP CONSTRAINT IF EXISTS ck_ppay_vat_dep_non_neg,
            DROP COLUMN IF EXISTS vat_deposit_amount,
            DROP COLUMN IF EXISTS principal_amount;
        ALTER TABLE invoicing_invoices
            DROP CONSTRAINT IF EXISTS ck_inv_eqaime_status,
            DROP COLUMN IF EXISTS eqaime_status;
        ALTER TABLE companies
            DROP CONSTRAINT IF EXISTS ck_companies_acct_method,
            DROP CONSTRAINT IF EXISTS ck_companies_voen_type,
            DROP COLUMN IF EXISTS accounting_method,
            DROP COLUMN IF EXISTS voen_type,
            DROP COLUMN IF EXISTS is_vat_payer;
        """
    )
