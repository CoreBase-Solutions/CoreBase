"""Phase 6 onboarding & AZ B2B schema: attachments, private notes, E-qaimə/contract refs.

Revision ID: 20261130_0006
Revises: 20261130_0005
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261130_0006"
down_revision: str | Sequence[str] | None = "20261130_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enable_forced_rls(table_name: str) -> None:
    op.execute(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY;')
    op.execute(f'ALTER TABLE "{table_name}" FORCE ROW LEVEL SECURITY;')
    op.execute(
        f"""
        CREATE POLICY tenant_isolation_{table_name} ON "{table_name}"
        USING (
            NULLIF(current_setting('app.tenant_id', true), '') IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
        )
        WITH CHECK (
            NULLIF(current_setting('app.tenant_id', true), '') IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
        );
        """
    )


def upgrade() -> None:
    op.create_table(
        "core_attachments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("resource_type", sa.String(48), nullable=False),
        sa.Column("resource_id", sa.String(128), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("size_bytes >= 0", name="ck_core_attachments_size"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "uploaded_by"],
            ["users.tenant_id", "users.id"],
            name="fk_core_attachments_uploader",
            ondelete="SET NULL",
        ),
    )
    op.create_index(
        "ix_core_attachments_resource",
        "core_attachments",
        ["tenant_id", "resource_type", "resource_id"],
    )
    _enable_forced_rls("core_attachments")

    op.add_column("parties", sa.Column("private_note", sa.Text(), nullable=True))

    op.add_column("invoicing_invoices", sa.Column("eqaime_number", sa.String(64), nullable=True))
    op.add_column("invoicing_invoices", sa.Column("contract_number", sa.String(64), nullable=True))
    op.add_column("invoicing_invoices", sa.Column("contract_date", sa.Date(), nullable=True))

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE core_attachments TO corebase_app;")


def downgrade() -> None:
    op.drop_column("invoicing_invoices", "contract_date")
    op.drop_column("invoicing_invoices", "contract_number")
    op.drop_column("invoicing_invoices", "eqaime_number")
    op.drop_column("parties", "private_note")
    op.drop_table("core_attachments")
