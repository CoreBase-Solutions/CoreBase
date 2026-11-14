"""Independent equipment register and maintenance requests."""

from alembic import op

revision = "0024_maintenance"
down_revision = "0023_sales_draft_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE maintenance_equipment (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            name varchar(120) NOT NULL CHECK (length(trim(name)) > 0),
            location varchar(120) NOT NULL DEFAULT '',
            UNIQUE (tenant_id, id)
        );
        CREATE TABLE maintenance_requests (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            equipment_id uuid NOT NULL,
            title varchar(160) NOT NULL CHECK (length(trim(title)) > 0),
            notes varchar(1000) NOT NULL DEFAULT '',
            status varchar(20) NOT NULL DEFAULT 'reported'
                CHECK (status IN ('reported', 'in_progress', 'repaired')),
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (tenant_id, equipment_id) REFERENCES maintenance_equipment(tenant_id, id)
        );
        CREATE INDEX ix_maintenance_equipment_name ON maintenance_equipment(tenant_id, name, id);
        CREATE INDEX ix_maintenance_requests_newest
            ON maintenance_requests(tenant_id, created_at DESC, id DESC);
    """)
    for table in ("maintenance_equipment", "maintenance_requests"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_scope ON {table}
            USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
        """)
    op.execute(
        "GRANT SELECT, INSERT ON maintenance_equipment, maintenance_requests TO corebase_app"
    )
    op.execute("GRANT UPDATE (status) ON maintenance_requests TO corebase_app")


def downgrade() -> None:
    raise NotImplementedError("Maintenance migrations are forward-only")
