"""Keep the recorded full receipt with its confirmed purchase order."""

from alembic import op

revision = "0021_purchase_order_receipts"
down_revision = "0020_inventory_stock_counts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE purchase_orders ADD COLUMN received_at timestamptz")
    op.execute("ALTER TABLE purchase_orders ADD COLUMN receipt_note varchar(500)")
    op.execute("""
        ALTER TABLE purchase_orders ADD CONSTRAINT ck_purchase_orders_receipt_confirmed
        CHECK (received_at IS NULL OR status = 'confirmed')
    """)
    op.execute("""
        ALTER TABLE purchase_orders ADD CONSTRAINT ck_purchase_orders_receipt_note
        CHECK (receipt_note IS NULL OR (received_at IS NOT NULL AND length(trim(receipt_note)) > 0))
    """)


def downgrade() -> None:
    raise NotImplementedError("Purchase order receipts are forward-only")
