"""Archive fleet vehicles while retaining their history."""

from alembic import op

revision = "0027_fleet_archive"
down_revision = "0026_fleet_services"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE fleet_vehicles ADD COLUMN archived_at timestamptz")
    op.execute("GRANT UPDATE (archived_at) ON fleet_vehicles TO corebase_app")


def downgrade() -> None:
    raise NotImplementedError("Fleet archiving is forward-only")
