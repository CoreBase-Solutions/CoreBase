"""Add an optional scheduled day to maintenance requests."""

from alembic import op

revision = "0035_repair_schedule"
down_revision = "0034_fleet_service_plan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE maintenance_requests ADD COLUMN scheduled_on date;
        GRANT UPDATE (scheduled_on) ON maintenance_requests TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Repair scheduling is forward-only")
