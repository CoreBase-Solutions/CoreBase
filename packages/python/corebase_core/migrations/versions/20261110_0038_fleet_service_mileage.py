"""Keep the optional mileage recorded when a vehicle was serviced."""

from alembic import op

revision = "0038_fleet_service_mileage"
down_revision = "0037_fleet_service_provider"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE fleet_services ADD COLUMN kilometers integer
            CHECK (kilometers BETWEEN 0 AND 99999999)
    """)


def downgrade() -> None:
    raise NotImplementedError("Fleet service mileage is forward-only")
