"""Record whether a maintenance request needs urgent attention."""

from alembic import op

revision = "0029_repair_priority"
down_revision = "0028_repair_status_version"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE maintenance_requests ADD COLUMN priority varchar(10) NOT NULL DEFAULT 'normal'
            CHECK (priority IN ('normal', 'urgent'));
    """)


def downgrade() -> None:
    raise NotImplementedError("Repair priority is forward-only")
