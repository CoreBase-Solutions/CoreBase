"""Version editable purchase drafts and retain existing approvals at version one."""

from alembic import op

revision = "0022_purchase_draft_versions"
down_revision = "0021_purchase_order_receipts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE purchase_orders ADD COLUMN draft_version integer NOT NULL DEFAULT 1")
    op.execute("""
        ALTER TABLE purchase_orders ADD CONSTRAINT ck_purchase_orders_draft_version
        CHECK (draft_version > 0)
    """)


def downgrade() -> None:
    raise NotImplementedError("Purchase draft versions are forward-only")
