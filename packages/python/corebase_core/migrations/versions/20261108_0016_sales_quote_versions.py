"""Version open quotations for optimistic editing."""

from alembic import op

revision = "0016_sales_quote_versions"
down_revision = "0015_projects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE sales_quotes ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version > 0)"
    )


def downgrade() -> None:
    raise NotImplementedError("Sales quotation versions are forward-only")
