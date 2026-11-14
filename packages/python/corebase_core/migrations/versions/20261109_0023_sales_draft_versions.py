"""Version editable sales drafts and retain legacy approvals at version one."""

from alembic import op

revision = "0023_sales_draft_versions"
down_revision = "0022_purchase_draft_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE sales_orders ADD COLUMN draft_version integer NOT NULL DEFAULT 1")
    op.execute("ALTER TABLE sales_orders ADD COLUMN draft_token uuid")
    op.execute("""
        ALTER TABLE sales_orders ADD CONSTRAINT ck_sales_orders_draft_version
        CHECK (draft_version > 0 AND ((draft_version = 1) = (draft_token IS NULL)))
    """)


def downgrade() -> None:
    raise NotImplementedError("Sales draft versions are forward-only")
