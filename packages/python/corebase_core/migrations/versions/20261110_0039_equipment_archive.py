"""Archive retired equipment while retaining maintenance history."""

from alembic import op

revision = "0039_equipment_archive"
down_revision = "0038_fleet_service_mileage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE maintenance_equipment ADD COLUMN archived_at timestamptz;
        GRANT UPDATE (archived_at) ON maintenance_equipment TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Equipment archiving is forward-only")
