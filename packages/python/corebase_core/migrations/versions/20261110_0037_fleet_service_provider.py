"""Record the optional provider of completed vehicle service."""

from alembic import op

revision = "0037_fleet_service_provider"
down_revision = "0036_preventive_maintenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE fleet_services ADD COLUMN provider varchar(120) NOT NULL DEFAULT ''")


def downgrade() -> None:
    raise NotImplementedError("Fleet service providers are forward-only")
