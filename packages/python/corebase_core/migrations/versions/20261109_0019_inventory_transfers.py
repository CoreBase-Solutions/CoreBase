"""Store immutable warehouse transfers and their paired stock movements."""

from alembic import op

revision = "0019_inventory_transfers"
down_revision = "0018_purchase_line_positions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE inventory_transfers (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            company_id uuid NOT NULL,
            source_warehouse_id uuid NOT NULL,
            destination_warehouse_id uuid NOT NULL,
            transfer_number varchar(100) NOT NULL,
            note varchar(500),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_inventory_transfers_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_inventory_transfers_number
                UNIQUE (tenant_id, company_id, transfer_number),
            CONSTRAINT ck_inventory_transfers_distinct_warehouses
                CHECK (source_warehouse_id <> destination_warehouse_id),
            CONSTRAINT fk_inventory_transfers_company FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies (id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_inventory_transfers_source FOREIGN KEY (source_warehouse_id, tenant_id)
                REFERENCES inventory_warehouses (id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_inventory_transfers_destination
                FOREIGN KEY (destination_warehouse_id, tenant_id)
                REFERENCES inventory_warehouses (id, tenant_id) ON DELETE RESTRICT
        )
    """)
    op.execute(
        "CREATE INDEX ix_inventory_transfers_history"
        " ON inventory_transfers (tenant_id, created_at DESC, id DESC)"
    )
    op.execute("ALTER TABLE inventory_transfers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE inventory_transfers FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation ON inventory_transfers
        USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
    """)
    op.execute("GRANT SELECT, INSERT ON inventory_transfers TO corebase_app")
    op.execute("ALTER TABLE inventory_stock_ledger ADD COLUMN transfer_id uuid")
    op.execute("""
        ALTER TABLE inventory_stock_ledger ADD CONSTRAINT fk_inventory_stock_ledger_transfer
        FOREIGN KEY (transfer_id, tenant_id)
        REFERENCES inventory_transfers (id, tenant_id) ON DELETE RESTRICT
    """)
    op.execute("""
        ALTER TABLE inventory_stock_ledger ADD CONSTRAINT ck_inventory_stock_ledger_transfer
        CHECK (
            (transfer_id IS NULL AND source_type <> 'inventory.transfer'
                AND entry_kind NOT IN ('transfer_in', 'transfer_out'))
            OR (transfer_id IS NOT NULL AND source_id IS NOT NULL AND source_id = transfer_id
                AND source_type = 'inventory.transfer'
                AND receipt_id IS NULL AND shipment_id IS NULL
                AND ((entry_kind = 'transfer_out' AND direction = -1)
                  OR (entry_kind = 'transfer_in' AND direction = 1)))
        )
    """)
    op.execute(
        "CREATE INDEX ix_inventory_stock_ledger_transfer"
        " ON inventory_stock_ledger (transfer_id) WHERE transfer_id IS NOT NULL"
    )


def downgrade() -> None:
    raise NotImplementedError("Inventory transfers are forward-only")
