"""Record physical stock counts and link any adjustment to the ledger."""

from alembic import op

revision = "0020_inventory_stock_counts"
down_revision = "0019_inventory_transfers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE inventory_stock_counts (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            company_id uuid NOT NULL,
            warehouse_id uuid NOT NULL,
            product_id uuid NOT NULL,
            count_number varchar(100) NOT NULL,
            previous_quantity numeric NOT NULL,
            counted_quantity numeric(20,6) NOT NULL,
            movement_count bigint NOT NULL,
            reason varchar(500) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_inventory_stock_counts_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_inventory_stock_counts_number
                UNIQUE (tenant_id, company_id, count_number),
            CONSTRAINT ck_inventory_stock_counts_quantity CHECK (counted_quantity >= 0),
            CONSTRAINT ck_inventory_stock_counts_revision CHECK (movement_count >= 0),
            CONSTRAINT ck_inventory_stock_counts_reason CHECK (length(trim(reason)) > 0),
            CONSTRAINT fk_inventory_stock_counts_company FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies (id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_inventory_stock_counts_warehouse FOREIGN KEY (warehouse_id, tenant_id)
                REFERENCES inventory_warehouses (id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_inventory_stock_counts_product FOREIGN KEY (product_id, tenant_id)
                REFERENCES inventory_products (id, tenant_id) ON DELETE RESTRICT
        )
    """)
    op.execute(
        "CREATE INDEX ix_inventory_stock_counts_history"
        " ON inventory_stock_counts (tenant_id, created_at DESC, id DESC)"
    )
    op.execute("ALTER TABLE inventory_stock_counts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE inventory_stock_counts FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation ON inventory_stock_counts
        USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
    """)
    op.execute("GRANT SELECT, INSERT ON inventory_stock_counts TO corebase_app")
    op.execute("ALTER TABLE inventory_stock_ledger ADD COLUMN stock_count_id uuid")
    op.execute("""
        ALTER TABLE inventory_stock_ledger ADD CONSTRAINT fk_inventory_stock_ledger_count
        FOREIGN KEY (stock_count_id, tenant_id)
        REFERENCES inventory_stock_counts (id, tenant_id) ON DELETE RESTRICT
    """)
    op.execute("""
        ALTER TABLE inventory_stock_ledger ADD CONSTRAINT ck_inventory_stock_ledger_count
        CHECK (
            (stock_count_id IS NULL AND source_type <> 'inventory.stock_count'
                AND entry_kind <> 'count_adjustment')
            OR (stock_count_id IS NOT NULL AND source_id IS NOT NULL AND source_id = stock_count_id
                AND source_type = 'inventory.stock_count' AND entry_kind = 'count_adjustment'
                AND receipt_id IS NULL AND shipment_id IS NULL AND transfer_id IS NULL)
        )
    """)


def downgrade() -> None:
    raise NotImplementedError("Inventory stock counts are forward-only")
