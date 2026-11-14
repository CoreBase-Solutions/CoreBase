"""Add an optional next service date to vehicles."""

from alembic import op

revision = "0034_fleet_service_plan"
down_revision = "0033_maintenance_equipment_edit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE fleet_vehicles ADD COLUMN next_service_on date;
        GRANT UPDATE (next_service_on) ON fleet_vehicles TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Fleet service planning is forward-only")
