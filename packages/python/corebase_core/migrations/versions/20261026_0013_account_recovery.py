"""Shared account recovery, independent of every business module."""

from alembic import op

revision = "0013_account_recovery"
down_revision = "0012_phase8_accounting_core"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE password_reset_tokens (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            user_id uuid NOT NULL,
            token_hash varchar(64) NOT NULL UNIQUE,
            created_at timestamp NOT NULL DEFAULT now(),
            expires_at timestamp NOT NULL,
            used_at timestamp,
            FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, id)
        );
        CREATE INDEX ix_reset_user ON password_reset_tokens(tenant_id, user_id, created_at);
        ALTER TABLE password_reset_tokens ENABLE ROW LEVEL SECURITY;
        ALTER TABLE password_reset_tokens FORCE ROW LEVEL SECURITY;
        CREATE POLICY reset_tenant ON password_reset_tokens
            USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid);
        GRANT SELECT, INSERT, UPDATE ON password_reset_tokens TO corebase_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Account recovery is forward-only")
