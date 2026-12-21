"""Faza 1A: Inventory costing (AVCO/FIFO), Auto-GL defaults, IAS 21 multicurrency & CBAR rates.

Revision ID: 20261221_0011
Revises: 20261221_0010
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "20261221_0011"
down_revision = "20261221_0010"
branch_labels = None
depends_on = None

NEW_TENANT_TABLES = (
    "inventory_product_categories",
    "inventory_fifo_layers",
    "acct_cost_centers",
    "acct_company_defaults",
)


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Inventory Product Categories, Extended Product Fields & Costing
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE inventory_product_categories (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            code VARCHAR(32) NOT NULL,
            name VARCHAR(200) NOT NULL,
            parent_id UUID NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_inv_prod_cat_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_inv_prod_cat_code UNIQUE (tenant_id, code),
            CONSTRAINT fk_inv_prod_cat_parent FOREIGN KEY (tenant_id, parent_id)
                REFERENCES inventory_product_categories(tenant_id, id)
                ON DELETE SET NULL (parent_id)
        );
        """
    )

    op.execute(
        """
        ALTER TABLE inventory_products
            ADD COLUMN product_type VARCHAR(16) NOT NULL DEFAULT 'storable',
            ADD COLUMN category_id UUID NULL,
            ADD COLUMN barcode VARCHAR(64) NULL,
            ADD COLUMN valuation_method VARCHAR(12) NOT NULL DEFAULT 'avco',
            ADD COLUMN income_account_id UUID NULL,
            ADD COLUMN expense_account_id UUID NULL,
            ADD COLUMN inventory_account_id UUID NULL;
        ALTER TABLE inventory_products
            ADD CONSTRAINT ck_inv_prod_type
                CHECK (product_type IN ('storable', 'service', 'consumable')),
            ADD CONSTRAINT ck_inv_prod_valuation
                CHECK (valuation_method IN ('avco', 'fifo')),
            ADD CONSTRAINT fk_inv_prod_category
                FOREIGN KEY (tenant_id, category_id)
                REFERENCES inventory_product_categories(tenant_id, id)
                ON DELETE SET NULL (category_id);
        CREATE UNIQUE INDEX uq_inv_products_tenant_barcode
            ON inventory_products (tenant_id, barcode)
            WHERE barcode IS NOT NULL;
        """
    )

    op.execute(
        """
        ALTER TABLE inventory_stock_balances
            ADD COLUMN total_value NUMERIC(20, 6) NOT NULL DEFAULT 0,
            ADD COLUMN avg_unit_cost NUMERIC(20, 6) NOT NULL DEFAULT 0;
        """
    )

    op.execute(
        """
        ALTER TABLE inventory_ledger_entries
            ADD COLUMN unit_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            ADD COLUMN total_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            ADD COLUMN balance_value_after NUMERIC(20, 6) NOT NULL DEFAULT 0;
        """
    )

    op.execute(
        """
        CREATE TABLE inventory_fifo_layers (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            warehouse_id UUID NOT NULL,
            product_id UUID NOT NULL,
            source_document_id UUID NOT NULL,
            received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            unit_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            original_quantity NUMERIC(20, 6) NOT NULL,
            remaining_quantity NUMERIC(20, 6) NOT NULL,
            CONSTRAINT ck_inv_fifo_orig_pos CHECK (original_quantity > 0),
            CONSTRAINT ck_inv_fifo_rem_non_neg CHECK (remaining_quantity >= 0),
            CONSTRAINT ck_inv_fifo_cost_non_neg CHECK (unit_cost >= 0),
            CONSTRAINT fk_inv_fifo_warehouse FOREIGN KEY (tenant_id, warehouse_id)
                REFERENCES inventory_warehouses(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_inv_fifo_product FOREIGN KEY (tenant_id, product_id)
                REFERENCES inventory_products(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_inv_fifo_doc FOREIGN KEY (tenant_id, source_document_id)
                REFERENCES inventory_documents(tenant_id, id) ON DELETE RESTRICT
        );
        CREATE INDEX ix_inv_fifo_open_layers
            ON inventory_fifo_layers (tenant_id, warehouse_id, product_id, received_at, id)
            WHERE remaining_quantity > 0;
        """
    )

    # Commercial document lines -> nullable product_id FK to inventory_products
    for table_name, fk_name in (
        ("sales_quotation_lines", "fk_sales_quote_lines_product"),
        ("sales_order_lines", "fk_sales_order_lines_product"),
        ("invoicing_invoice_lines", "fk_inv_invoice_lines_product"),
        ("purchase_order_lines", "fk_purchase_order_lines_product"),
        ("purchase_bill_lines", "fk_purchase_bill_lines_product"),
    ):
        op.execute(
            f"""
            ALTER TABLE {table_name} ADD COLUMN product_id UUID NULL;
            ALTER TABLE {table_name}
                ADD CONSTRAINT {fk_name}
                FOREIGN KEY (tenant_id, product_id)
                REFERENCES inventory_products(tenant_id, id)
                ON DELETE SET NULL (product_id);
            """
        )

    # ------------------------------------------------------------------
    # 2. Global CBAR FX Rates Table (persisted daily official rates)
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE cbar_rates (
            rate_date DATE NOT NULL,
            currency_code VARCHAR(3) NOT NULL,
            nominal INTEGER NOT NULL DEFAULT 1,
            value_azn NUMERIC(20, 6) NOT NULL,
            rate_per_unit NUMERIC(20, 6) NOT NULL,
            fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (rate_date, currency_code),
            CONSTRAINT ck_cbar_nominal_pos CHECK (nominal > 0),
            CONSTRAINT ck_cbar_rate_pos CHECK (rate_per_unit > 0)
        );
        CREATE INDEX ix_cbar_rates_ccy_date ON cbar_rates (currency_code, rate_date DESC);
        GRANT SELECT, INSERT, UPDATE ON TABLE cbar_rates TO corebase_app;
        """
    )

    # ------------------------------------------------------------------
    # 3. Accounting Cost Centers, Auto-GL Defaults & IAS 21 Multicurrency
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE acct_cost_centers (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            code VARCHAR(32) NOT NULL,
            name VARCHAR(200) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_acct_cc_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_acct_cc_company_code UNIQUE (tenant_id, company_id, code),
            CONSTRAINT fk_acct_cc_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );
        """
    )

    op.execute(
        """
        CREATE TABLE acct_company_defaults (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            auto_post_enabled BOOLEAN NOT NULL DEFAULT false,
            auto_post_mode VARCHAR(12) NOT NULL DEFAULT 'draft',
            default_journal_id UUID NULL,
            ar_account_id UUID NULL,
            ap_account_id UUID NULL,
            output_vat_account_id UUID NULL,
            input_vat_account_id UUID NULL,
            vat_deposit_account_id UUID NULL,
            cash_account_id UUID NULL,
            bank_account_id UUID NULL,
            inventory_account_id UUID NULL,
            cogs_account_id UUID NULL,
            revenue_account_id UUID NULL,
            expense_account_id UUID NULL,
            fx_gain_account_id UUID NULL,
            fx_loss_account_id UUID NULL,
            income_summary_account_id UUID NULL,
            retained_earnings_account_id UUID NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_acct_defaults_company UNIQUE (tenant_id, company_id),
            CONSTRAINT ck_acct_defaults_mode CHECK (auto_post_mode IN ('draft', 'posted')),
            CONSTRAINT fk_acct_defaults_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );
        """
    )

    # Temporarily allow backfilling base columns on already-posted journal entries/lines
    op.execute(
        """
        ALTER TABLE acct_journal_entries DISABLE TRIGGER trg_acct_je_immutable;
        ALTER TABLE acct_journal_lines DISABLE TRIGGER trg_acct_jl_immutable;

        ALTER TABLE acct_journal_entries
            ADD COLUMN fx_rate NUMERIC(20, 6) NOT NULL DEFAULT 1.000000,
            ADD COLUMN base_currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            ADD COLUMN total_base_debit NUMERIC(20, 6) NOT NULL DEFAULT 0,
            ADD COLUMN total_base_credit NUMERIC(20, 6) NOT NULL DEFAULT 0;

        UPDATE acct_journal_entries je
           SET base_currency = COALESCE(
                   (SELECT c.currency FROM companies c WHERE c.id = je.company_id),
                   je.currency
               ),
               total_base_debit = je.total_debit,
               total_base_credit = je.total_credit;

        ALTER TABLE acct_journal_entries
            ADD CONSTRAINT ck_acct_je_fx_pos CHECK (fx_rate > 0),
            ADD CONSTRAINT ck_acct_je_base_balanced CHECK (total_base_debit = total_base_credit);

        ALTER TABLE acct_journal_lines
            ADD COLUMN base_debit NUMERIC(20, 6) NOT NULL DEFAULT 0,
            ADD COLUMN base_credit NUMERIC(20, 6) NOT NULL DEFAULT 0,
            ADD COLUMN party_id UUID NULL,
            ADD COLUMN cost_center_id UUID NULL;

        UPDATE acct_journal_lines
           SET base_debit = debit,
               base_credit = credit;

        ALTER TABLE acct_journal_lines
            ADD CONSTRAINT fk_acct_jl_party FOREIGN KEY (tenant_id, party_id)
                REFERENCES parties(tenant_id, id) ON DELETE SET NULL (party_id),
            ADD CONSTRAINT fk_acct_jl_cost_center FOREIGN KEY (tenant_id, cost_center_id)
                REFERENCES acct_cost_centers(tenant_id, id) ON DELETE SET NULL (cost_center_id);

        ALTER TABLE acct_journal_entries ENABLE TRIGGER trg_acct_je_immutable;
        ALTER TABLE acct_journal_lines ENABLE TRIGGER trg_acct_jl_immutable;
        """
    )

    # Enable Forced RLS & grant corebase_app on all new tenant tables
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
        ALTER TABLE acct_journal_entries DISABLE TRIGGER trg_acct_je_immutable;
        ALTER TABLE acct_journal_lines DISABLE TRIGGER trg_acct_jl_immutable;
        ALTER TABLE acct_journal_lines
            DROP COLUMN IF EXISTS cost_center_id,
            DROP COLUMN IF EXISTS party_id,
            DROP COLUMN IF EXISTS base_credit,
            DROP COLUMN IF EXISTS base_debit;
        ALTER TABLE acct_journal_entries
            DROP CONSTRAINT IF EXISTS ck_acct_je_base_balanced,
            DROP CONSTRAINT IF EXISTS ck_acct_je_fx_pos,
            DROP COLUMN IF EXISTS total_base_credit,
            DROP COLUMN IF EXISTS total_base_debit,
            DROP COLUMN IF EXISTS base_currency,
            DROP COLUMN IF EXISTS fx_rate;
        ALTER TABLE acct_journal_entries ENABLE TRIGGER trg_acct_je_immutable;
        ALTER TABLE acct_journal_lines ENABLE TRIGGER trg_acct_jl_immutable;
        """
    )

    op.execute("DROP TABLE IF EXISTS cbar_rates CASCADE;")

    for table_name in (
        "purchase_bill_lines",
        "purchase_order_lines",
        "invoicing_invoice_lines",
        "sales_order_lines",
        "sales_quotation_lines",
    ):
        op.execute(f"ALTER TABLE {table_name} DROP COLUMN IF EXISTS product_id;")

    op.execute(
        """
        ALTER TABLE inventory_ledger_entries
            DROP COLUMN IF EXISTS balance_value_after,
            DROP COLUMN IF EXISTS total_cost,
            DROP COLUMN IF EXISTS unit_cost;
        ALTER TABLE inventory_stock_balances
            DROP COLUMN IF EXISTS avg_unit_cost,
            DROP COLUMN IF EXISTS total_value;
        DROP INDEX IF EXISTS uq_inv_products_tenant_barcode;
        ALTER TABLE inventory_products
            DROP COLUMN IF EXISTS inventory_account_id,
            DROP COLUMN IF EXISTS expense_account_id,
            DROP COLUMN IF EXISTS income_account_id,
            DROP COLUMN IF EXISTS valuation_method,
            DROP COLUMN IF EXISTS barcode,
            DROP COLUMN IF EXISTS category_id,
            DROP COLUMN IF EXISTS product_type;
        """
    )
