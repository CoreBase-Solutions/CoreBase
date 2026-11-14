"""Keep Purchase items in their entered order through edits and conversion."""

from alembic import op

revision = "0018_purchase_line_positions"
down_revision = "0017_sales_line_positions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table, parent in (("purchase_rfq_lines", "rfq_id"), ("purchase_order_lines", "order_id")):
        op.execute(f"ALTER TABLE {table} ADD COLUMN position integer")
        # The original entry order cannot be reconstructed. Preserve exactly
        # the deterministic created_at/id order exposed by the old reader.
        op.execute(
            f"WITH ordered AS (SELECT id, row_number() OVER "
            f"(PARTITION BY tenant_id, {parent} ORDER BY created_at, id) AS ordinal FROM {table}) "
            f"UPDATE {table} AS line SET position=ordered.ordinal FROM ordered "
            "WHERE line.id=ordered.id"
        )
        op.execute(f"ALTER TABLE {table} ALTER COLUMN position SET NOT NULL")
        op.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT ck_{table}_position_positive CHECK (position > 0)"
        )
        op.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT uq_{table}_position UNIQUE ({parent}, position)"
        )


def downgrade() -> None:
    raise NotImplementedError("Purchase line positions are forward-only")
