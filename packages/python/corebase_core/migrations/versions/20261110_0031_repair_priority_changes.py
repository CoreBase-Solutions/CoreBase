"""Keep the original repair priority for safe creation retries."""

from alembic import op

revision = "0031_repair_priority_changes"
down_revision = "0030_fleet_vehicle_edit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE maintenance_requests ADD COLUMN priority_override varchar(10)
            CHECK (priority_override IN ('normal', 'urgent'));
        GRANT UPDATE (priority_override) ON maintenance_requests TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Repair priority changes are forward-only")
