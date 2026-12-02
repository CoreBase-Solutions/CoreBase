"""Phase 5 client-ready schema: company tax regime & bank/legal requisites.

Revision ID: 20261130_0005
Revises: 20261126_0004
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261130_0005"
down_revision: str | Sequence[str] | None = "20261126_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "companies",
        sa.Column("tax_regime", sa.String(24), nullable=False, server_default="simplified"),
    )
    op.add_column("companies", sa.Column("legal_address", sa.String(300), nullable=True))
    op.add_column("companies", sa.Column("bank_name", sa.String(150), nullable=True))
    op.add_column("companies", sa.Column("iban", sa.String(64), nullable=True))
    op.add_column("companies", sa.Column("swift", sa.String(32), nullable=True))
    op.create_check_constraint(
        "ck_companies_tax_regime",
        "companies",
        "tax_regime IN ('simplified', 'vat', 'profit')",
    )

    op.add_column("parties", sa.Column("legal_address", sa.String(300), nullable=True))
    op.add_column("parties", sa.Column("bank_name", sa.String(150), nullable=True))
    op.add_column("parties", sa.Column("iban", sa.String(64), nullable=True))
    op.add_column("parties", sa.Column("swift", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("parties", "swift")
    op.drop_column("parties", "iban")
    op.drop_column("parties", "bank_name")
    op.drop_column("parties", "legal_address")

    op.drop_constraint("ck_companies_tax_regime", "companies", type_="check")
    op.drop_column("companies", "swift")
    op.drop_column("companies", "iban")
    op.drop_column("companies", "bank_name")
    op.drop_column("companies", "legal_address")
    op.drop_column("companies", "tax_regime")
