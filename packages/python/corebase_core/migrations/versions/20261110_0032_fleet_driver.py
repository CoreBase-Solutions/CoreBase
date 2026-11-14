"""Keep an optional driver name on each Fleet vehicle."""

from alembic import op

revision = "0032_fleet_driver"
down_revision = "0031_repair_priority_changes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE fleet_vehicles ADD COLUMN driver varchar(120) NOT NULL DEFAULT '';
        GRANT UPDATE (driver) ON fleet_vehicles TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Fleet driver assignment is forward-only")
