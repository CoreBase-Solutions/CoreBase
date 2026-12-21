"""Faza 5-6: AYNA E-ENQ Waybills, DataMatrix Track & Trace, and ESG Scope 1-2 Carbon Ledger.

Revision ID: 20261221_0016
Revises: 20261221_0015
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "20261221_0016"
down_revision = "20261221_0015"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "transport_waybills",
    "track_trace_codes",
    "esg_emissions",
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE transport_waybills (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            waybill_number VARCHAR(48) NOT NULL,
            dispatch_date DATE NOT NULL,
            driver_name VARCHAR(200) NOT NULL,
            driver_license VARCHAR(64) NULL,
            vehicle_plate VARCHAR(32) NOT NULL,
            origin_address VARCHAR(300) NOT NULL,
            destination_address VARCHAR(300) NOT NULL,
            cargo_description VARCHAR(300) NOT NULL,
            cargo_weight_kg NUMERIC(20, 4) NOT NULL DEFAULT 0,
            linked_invoice_id UUID NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'issued',
            xml_exported_at TIMESTAMPTZ NULL,
            created_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_waybill_num UNIQUE (tenant_id, company_id, waybill_number),
            CONSTRAINT ck_waybill_status CHECK (status IN ('draft', 'issued', 'delivered', 'cancelled')),
            CONSTRAINT fk_waybill_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE track_trace_codes (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            product_id UUID NULL,
            datamatrix_code VARCHAR(160) NOT NULL,
            gtin VARCHAR(32) NULL,
            serial VARCHAR(64) NULL,
            batch_lot VARCHAR(64) NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'in_stock',
            linked_invoice_id UUID NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_tt_datamatrix UNIQUE (tenant_id, datamatrix_code),
            CONSTRAINT ck_tt_status CHECK (status IN ('in_stock', 'sold', 'exported', 'written_off')),
            CONSTRAINT fk_tt_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE esg_emissions (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            period_year INTEGER NOT NULL,
            period_month INTEGER NOT NULL,
            scope VARCHAR(16) NOT NULL DEFAULT 'scope_1',
            category VARCHAR(32) NOT NULL,
            activity_amount NUMERIC(20, 6) NOT NULL,
            activity_unit VARCHAR(24) NOT NULL DEFAULT 'kWh',
            emission_factor_kg_co2e NUMERIC(20, 6) NOT NULL,
            co2e_kg NUMERIC(20, 6) NOT NULL,
            notes TEXT NULL,
            created_by UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_esg_scope CHECK (scope IN ('scope_1', 'scope_2')),
            CONSTRAINT ck_esg_month CHECK (period_month >= 1 AND period_month <= 12),
            CONSTRAINT fk_esg_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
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
