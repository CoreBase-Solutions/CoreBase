"""Standalone fleet vehicles and append-only odometer readings."""

from alembic import op

revision = "0025_fleet"
down_revision = "0024_maintenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE fleet_vehicles (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            name varchar(120) NOT NULL,
            plate varchar(32) NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, plate)
        );
        CREATE TABLE fleet_odometer (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            vehicle_id uuid NOT NULL,
            kilometers integer NOT NULL CHECK (kilometers BETWEEN 0 AND 99999999),
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (tenant_id, vehicle_id) REFERENCES fleet_vehicles(tenant_id, id)
        );
        CREATE INDEX ix_fleet_odometer_vehicle
            ON fleet_odometer(tenant_id, vehicle_id, kilometers DESC, id DESC);
    """)
    for table in ("fleet_vehicles", "fleet_odometer"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_scope ON {table}
            USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
        """)
    op.execute("GRANT SELECT, INSERT ON fleet_vehicles, fleet_odometer TO corebase_app")


def downgrade() -> None:
    raise NotImplementedError("Fleet migrations are forward-only")
