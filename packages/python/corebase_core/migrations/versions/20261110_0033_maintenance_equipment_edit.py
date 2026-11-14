"""Allow equipment edits while retaining the original details for save retries."""

from alembic import op

revision = "0033_maintenance_equipment_edit"
down_revision = "0032_fleet_driver"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE maintenance_equipment
            ADD COLUMN original_name varchar(120),
            ADD COLUMN original_location varchar(120);
        GRANT UPDATE (name, location, original_name, original_location)
            ON maintenance_equipment TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Maintenance equipment edits are forward-only")
