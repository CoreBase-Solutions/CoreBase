"""Allow cancellation of open maintenance requests."""

from alembic import op

revision = "0040_maintenance_cancel"
down_revision = "0039_equipment_archive"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE maintenance_requests DROP CONSTRAINT maintenance_requests_status_check;
        ALTER TABLE maintenance_requests ADD CONSTRAINT maintenance_requests_status_check
            CHECK (status IN ('reported', 'in_progress', 'repaired', 'cancelled'));
    """)


def downgrade() -> None:
    raise NotImplementedError("Maintenance cancellation is forward-only")
