"""Support preventive requests and preserve the date of the original save."""

from alembic import op

revision = "0036_preventive_maintenance"
down_revision = "0035_repair_schedule"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE maintenance_requests
            ADD COLUMN maintenance_type varchar(10) NOT NULL DEFAULT 'corrective'
                CHECK (maintenance_type IN ('corrective', 'preventive')),
            ADD COLUMN initial_scheduled_on date,
            ADD CHECK (maintenance_type <> 'preventive'
                OR (scheduled_on IS NOT NULL AND initial_scheduled_on IS NOT NULL));
    """)


def downgrade() -> None:
    raise NotImplementedError("Preventive maintenance is forward-only")
