"""Faza 4: Fixed Assets, WMS Lots/Landed Cost, POS/E-Kassa, Light MRP, API Keys & Webhooks.

Revision ID: 20261221_0015
Revises: 20261221_0014
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "20261221_0015"
down_revision = "20261221_0014"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "fa_assets",
    "fa_depreciation_entries",
    "pos_shifts",
    "pos_receipts",
    "mrp_boms",
    "mrp_bom_lines",
    "mrp_work_orders",
    "inventory_lots",
    "inventory_landed_costs",
    "api_keys",
    "webhook_endpoints",
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE fa_assets (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            asset_code VARCHAR(32) NOT NULL,
            name VARCHAR(200) NOT NULL,
            category VARCHAR(32) NOT NULL DEFAULT 'machinery_20',
            acquisition_date DATE NOT NULL,
            acquisition_cost NUMERIC(20, 6) NOT NULL,
            salvage_value NUMERIC(20, 6) NOT NULL DEFAULT 0,
            useful_life_months INTEGER NOT NULL DEFAULT 60,
            tax_rate_percent NUMERIC(6, 2) NOT NULL DEFAULT 20.00,
            ifrs_accum_dep NUMERIC(20, 6) NOT NULL DEFAULT 0,
            ifrs_nbv NUMERIC(20, 6) NOT NULL,
            tax_accum_dep NUMERIC(20, 6) NOT NULL DEFAULT 0,
            tax_nbv NUMERIC(20, 6) NOT NULL,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            status VARCHAR(16) NOT NULL DEFAULT 'active',
            disposal_date DATE NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_fa_asset_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_fa_asset_code UNIQUE (tenant_id, company_id, asset_code),
            CONSTRAINT ck_fa_cost_pos CHECK (acquisition_cost > 0),
            CONSTRAINT ck_fa_status CHECK (status IN ('active', 'disposed')),
            CONSTRAINT fk_fa_asset_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE fa_depreciation_entries (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            asset_id UUID NOT NULL,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            ifrs_amount NUMERIC(20, 6) NOT NULL,
            tax_amount NUMERIC(20, 6) NOT NULL,
            ifrs_nbv_after NUMERIC(20, 6) NOT NULL,
            tax_nbv_after NUMERIC(20, 6) NOT NULL,
            created_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_fa_dep_asset_ym UNIQUE (tenant_id, asset_id, year, month),
            CONSTRAINT fk_fa_dep_asset FOREIGN KEY (tenant_id, asset_id)
                REFERENCES fa_assets(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE pos_shifts (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            shift_number VARCHAR(48) NOT NULL,
            terminal_code VARCHAR(32) NOT NULL DEFAULT 'POS-01',
            ekassa_driver VARCHAR(32) NOT NULL DEFAULT 'mock_nka',
            opened_by UUID NOT NULL,
            opened_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            closed_at TIMESTAMPTZ NULL,
            opening_cash NUMERIC(20, 6) NOT NULL DEFAULT 0,
            closing_cash NUMERIC(20, 6) NULL,
            total_cash_sales NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_card_sales NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_refunds NUMERIC(20, 6) NOT NULL DEFAULT 0,
            status VARCHAR(16) NOT NULL DEFAULT 'open',
            CONSTRAINT uq_pos_shift_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT ck_pos_shift_status CHECK (status IN ('open', 'closed')),
            CONSTRAINT fk_pos_shift_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE pos_receipts (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            shift_id UUID NOT NULL,
            receipt_number VARCHAR(48) NOT NULL,
            receipt_type VARCHAR(16) NOT NULL DEFAULT 'sale',
            cash_amount NUMERIC(20, 6) NOT NULL DEFAULT 0,
            card_amount NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_amount NUMERIC(20, 6) NOT NULL,
            vat_amount NUMERIC(20, 6) NOT NULL DEFAULT 0,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            fiscal_document_id VARCHAR(120) NULL,
            fiscal_qr_url VARCHAR(500) NULL,
            items_json JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_pos_rcpt_type CHECK (receipt_type IN ('sale', 'refund')),
            CONSTRAINT fk_pos_rcpt_shift FOREIGN KEY (tenant_id, shift_id)
                REFERENCES pos_shifts(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE mrp_boms (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            code VARCHAR(32) NOT NULL,
            name VARCHAR(200) NOT NULL,
            finished_product_id UUID NOT NULL,
            output_quantity NUMERIC(20, 6) NOT NULL DEFAULT 1,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_mrp_bom_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_mrp_bom_code UNIQUE (tenant_id, company_id, code),
            CONSTRAINT fk_mrp_bom_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE mrp_bom_lines (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            bom_id UUID NOT NULL,
            component_product_id UUID NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            unit_cost_estimate NUMERIC(20, 6) NOT NULL DEFAULT 0,
            CONSTRAINT fk_mrp_bom_line FOREIGN KEY (tenant_id, bom_id)
                REFERENCES mrp_boms(tenant_id, id) ON DELETE CASCADE
        );

        CREATE TABLE mrp_work_orders (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            order_number VARCHAR(48) NOT NULL,
            bom_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            cost_center_id UUID NULL,
            planned_quantity NUMERIC(20, 6) NOT NULL,
            produced_quantity NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_material_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            unit_production_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            status VARCHAR(16) NOT NULL DEFAULT 'draft',
            created_by UUID NOT NULL,
            completed_at TIMESTAMPTZ NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_mrp_wo_status CHECK (status IN ('draft', 'in_progress', 'completed', 'cancelled')),
            CONSTRAINT fk_mrp_wo_bom FOREIGN KEY (tenant_id, bom_id)
                REFERENCES mrp_boms(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE inventory_lots (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            product_id UUID NOT NULL,
            lot_number VARCHAR(64) NOT NULL,
            serial_number VARCHAR(64) NULL,
            bin_location VARCHAR(64) NULL,
            expiry_date DATE NULL,
            quantity_on_hand NUMERIC(20, 6) NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_inv_lot_qty CHECK (quantity_on_hand >= 0),
            CONSTRAINT fk_inv_lot_wh FOREIGN KEY (tenant_id, warehouse_id)
                REFERENCES inventory_warehouses(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_inv_lot_prod FOREIGN KEY (tenant_id, product_id)
                REFERENCES inventory_products(tenant_id, id) ON DELETE RESTRICT
        );
        CREATE INDEX ix_inv_lots_fefo ON inventory_lots (tenant_id, product_id, expiry_date ASC NULLS LAST);

        CREATE TABLE inventory_landed_costs (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            reference VARCHAR(48) NOT NULL,
            customs_declaration_no VARCHAR(64) NULL,
            allocation_method VARCHAR(24) NOT NULL DEFAULT 'by_value',
            customs_duty NUMERIC(20, 6) NOT NULL DEFAULT 0,
            import_vat NUMERIC(20, 6) NOT NULL DEFAULT 0,
            freight_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            broker_fee NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_landed_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            status VARCHAR(16) NOT NULL DEFAULT 'allocated',
            allocations_json JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT fk_inv_lc_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE api_keys (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            name VARCHAR(120) NOT NULL,
            key_prefix VARCHAR(16) NOT NULL,
            key_hash VARCHAR(64) NOT NULL UNIQUE,
            scopes JSONB NOT NULL DEFAULT '[]'::jsonb,
            is_active BOOLEAN NOT NULL DEFAULT true,
            last_used_at TIMESTAMPTZ NULL,
            created_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        CREATE TABLE webhook_endpoints (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            name VARCHAR(120) NOT NULL,
            url VARCHAR(500) NOT NULL,
            signing_secret VARCHAR(128) NOT NULL,
            event_types JSONB NOT NULL DEFAULT '[]'::jsonb,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )

    for tbl in NEW_TABLES:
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
    for tbl in reversed(NEW_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {tbl} CASCADE;")
