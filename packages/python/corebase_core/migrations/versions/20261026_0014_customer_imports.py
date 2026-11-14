"""Durable retry protection for shared customer imports."""

from alembic import op

revision = "0014_customer_imports"
down_revision = "0013_account_recovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE foundation_import_batches (
            id uuid NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            payload_hash varchar(64) NOT NULL,
            party_ids jsonb NOT NULL DEFAULT '[]',
            created_at timestamp NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, id)
        );
        ALTER TABLE foundation_import_batches ENABLE ROW LEVEL SECURITY;
        ALTER TABLE foundation_import_batches FORCE ROW LEVEL SECURITY;
        CREATE POLICY import_tenant ON foundation_import_batches
            USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid);
        GRANT SELECT, INSERT, UPDATE ON foundation_import_batches TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Customer imports are forward-only")
