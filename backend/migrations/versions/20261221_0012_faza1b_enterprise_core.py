"""Faza 1B: TOTP MFA, password reset tokens, yearly numbering, discounts, ATP stock reservation.

Revision ID: 20261221_0012
Revises: 20261221_0011
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "20261221_0012"
down_revision = "20261221_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. TOTP MFA columns on users + session metadata
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN totp_secret VARCHAR(64) NULL,
            ADD COLUMN totp_enabled BOOLEAN NOT NULL DEFAULT false;
        ALTER TABLE sessions
            ADD COLUMN ip_address VARCHAR(64) NULL,
            ADD COLUMN user_agent VARCHAR(255) NULL;
        """
    )

    # 2. Password reset tokens (tenant-scoped Forced RLS + SECURITY DEFINER lookup)
    op.execute(
        """
        CREATE TABLE password_reset_tokens (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            user_id UUID NOT NULL,
            token_hash VARCHAR(64) NOT NULL UNIQUE,
            expires_at TIMESTAMPTZ NOT NULL,
            used_at TIMESTAMPTZ NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT fk_pw_reset_user FOREIGN KEY (tenant_id, user_id)
                REFERENCES users(tenant_id, id) ON DELETE CASCADE
        );
        CREATE INDEX ix_pw_reset_expires ON password_reset_tokens (expires_at);
        ALTER TABLE password_reset_tokens ENABLE ROW LEVEL SECURITY;
        ALTER TABLE password_reset_tokens FORCE ROW LEVEL SECURITY;
        CREATE POLICY tenant_isolation_password_reset_tokens ON password_reset_tokens
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE password_reset_tokens TO corebase_app;

        CREATE OR REPLACE FUNCTION core_lookup_reset_token_tenant(p_token_hash TEXT)
        RETURNS UUID
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT tenant_id
              FROM password_reset_tokens
             WHERE token_hash = p_token_hash
               AND used_at IS NULL
               AND expires_at > now()
             LIMIT 1;
        $$;
        REVOKE ALL ON FUNCTION core_lookup_reset_token_tenant(TEXT) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION core_lookup_reset_token_tenant(TEXT) TO corebase_app;
        """
    )

    # 3. Yearly resetting document number series
    op.execute(
        """
        ALTER TABLE number_series
            ADD COLUMN reset_yearly BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN last_reset_year INTEGER NULL;
        """
    )

    # 4. Stock reservation (ATP) on inventory_stock_balances
    op.execute(
        """
        ALTER TABLE inventory_stock_balances
            ADD COLUMN reserved_quantity NUMERIC(20, 6) NOT NULL DEFAULT 0;
        ALTER TABLE inventory_stock_balances
            ADD CONSTRAINT ck_inv_balance_reserved_bounds
                CHECK (reserved_quantity >= 0 AND reserved_quantity <= quantity_on_hand);
        """
    )

    # 5. Discounts on commercial document lines + payment terms on orders/quotes
    for tbl in (
        "sales_quotation_lines",
        "sales_order_lines",
        "invoicing_invoice_lines",
        "purchase_order_lines",
        "purchase_bill_lines",
    ):
        op.execute(
            f"""
            ALTER TABLE {tbl}
                ADD COLUMN discount_percent NUMERIC(10, 4) NOT NULL DEFAULT 0;
            ALTER TABLE {tbl}
                ADD CONSTRAINT ck_{tbl}_discount_range
                    CHECK (discount_percent >= 0 AND discount_percent <= 100);
            """
        )

    for tbl in ("sales_quotations", "sales_orders", "purchase_orders"):
        op.execute(
            f"""
            ALTER TABLE {tbl}
                ADD COLUMN payment_terms_days INTEGER NULL;
            ALTER TABLE {tbl}
                ADD CONSTRAINT ck_{tbl}_payment_terms_non_neg
                    CHECK (payment_terms_days IS NULL OR payment_terms_days >= 0);
            """
        )


def downgrade() -> None:
    for tbl in ("purchase_orders", "sales_orders", "sales_quotations"):
        op.execute(f"ALTER TABLE {tbl} DROP COLUMN IF EXISTS payment_terms_days;")
    for tbl in (
        "purchase_bill_lines",
        "purchase_order_lines",
        "invoicing_invoice_lines",
        "sales_order_lines",
        "sales_quotation_lines",
    ):
        op.execute(f"ALTER TABLE {tbl} DROP COLUMN IF EXISTS discount_percent;")
    op.execute(
        """
        ALTER TABLE inventory_stock_balances
            DROP CONSTRAINT IF EXISTS ck_inv_balance_reserved_bounds,
            DROP COLUMN IF EXISTS reserved_quantity;
        ALTER TABLE number_series
            DROP COLUMN IF EXISTS last_reset_year,
            DROP COLUMN IF EXISTS reset_yearly;
        DROP FUNCTION IF EXISTS core_lookup_reset_token_tenant(TEXT);
        DROP TABLE IF EXISTS password_reset_tokens CASCADE;
        ALTER TABLE sessions
            DROP COLUMN IF EXISTS user_agent,
            DROP COLUMN IF EXISTS ip_address;
        ALTER TABLE users
            DROP COLUMN IF EXISTS totp_enabled,
            DROP COLUMN IF EXISTS totp_secret;
        """
    )
