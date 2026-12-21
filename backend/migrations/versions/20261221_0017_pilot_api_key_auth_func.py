"""Pilot Readiness: SECURITY DEFINER API key lookup function for stateless X-API-Key auth.

Revision ID: 20261221_0017
Revises: 20261221_0016
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "20261221_0017"
down_revision = "20261221_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION core_lookup_api_key(p_key_hash VARCHAR(64))
        RETURNS TABLE (
            api_key_id UUID,
            tenant_id UUID,
            user_id UUID,
            email VARCHAR(254),
            display_name VARCHAR(150),
            scopes JSONB
        )
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT
                k.id AS api_key_id,
                k.tenant_id,
                u.id AS user_id,
                u.email,
                u.display_name,
                k.scopes
            FROM api_keys k
            JOIN tenants t ON t.id = k.tenant_id AND t.is_active = true
            JOIN users u ON u.tenant_id = k.tenant_id AND u.id = k.created_by AND u.is_active = true
            WHERE k.key_hash = p_key_hash
              AND k.is_active = true
            LIMIT 1;
        $$;

        REVOKE ALL ON FUNCTION core_lookup_api_key(VARCHAR) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION core_lookup_api_key(VARCHAR) TO corebase_app;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS core_lookup_api_key(VARCHAR);")
