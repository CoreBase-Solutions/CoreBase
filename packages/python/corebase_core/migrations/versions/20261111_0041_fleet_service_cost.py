"""Record an optional cost for completed Fleet services."""

from alembic import op

revision = "0041_fleet_service_cost"
down_revision = "0040_maintenance_cancel"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE fleet_services
            ADD COLUMN cost numeric(14, 2) CHECK (cost >= 0),
            ADD COLUMN currency varchar(3) CHECK (currency ~ '^[A-Z]{3}$'),
            ADD CONSTRAINT fleet_service_cost_currency_pair
                CHECK ((cost IS NULL) = (currency IS NULL))
    """)


def downgrade() -> None:
    raise NotImplementedError("Fleet service cost is forward-only")
