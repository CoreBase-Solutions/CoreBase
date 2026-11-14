"""Version repair transitions so an old completion cannot close a reopened repair."""

from alembic import op

revision = "0028_repair_status_version"
down_revision = "0027_fleet_archive"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE maintenance_requests ADD COLUMN status_version integer NOT NULL DEFAULT 1
            CHECK (status_version > 0);
        UPDATE maintenance_requests SET status_version =
            CASE status WHEN 'in_progress' THEN 2 WHEN 'repaired' THEN 3 ELSE 1 END
            WHERE status <> 'reported';
        GRANT UPDATE (status_version) ON maintenance_requests TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Repair status versions are forward-only")
