"""Append-only service history for each fleet vehicle."""

from alembic import op

revision = "0026_fleet_services"
down_revision = "0025_fleet"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE fleet_services (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            vehicle_id uuid NOT NULL,
            serviced_on date NOT NULL,
            description varchar(160) NOT NULL CHECK (length(trim(description)) > 0),
            notes varchar(1000) NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (tenant_id, vehicle_id) REFERENCES fleet_vehicles(tenant_id, id)
        );
        CREATE INDEX ix_fleet_services_vehicle
            ON fleet_services(tenant_id, vehicle_id, serviced_on DESC, created_at DESC, id DESC);
        ALTER TABLE fleet_services ENABLE ROW LEVEL SECURITY;
        ALTER TABLE fleet_services FORCE ROW LEVEL SECURITY;
        CREATE POLICY tenant_scope ON fleet_services
            USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid);
        GRANT SELECT, INSERT ON fleet_services TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Fleet service migrations are forward-only")
