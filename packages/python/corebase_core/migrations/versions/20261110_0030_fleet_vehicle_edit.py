"""Allow authorized changes to a fleet vehicle's identifying fields."""

from alembic import op

revision = "0030_fleet_vehicle_edit"
down_revision = "0029_repair_priority"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT UPDATE (name, plate) ON fleet_vehicles TO corebase_app")


def downgrade() -> None:
    raise NotImplementedError("Fleet vehicle edits are forward-only")
