"""Phase 1 hardening: a disabled tenant cannot hold live sessions.

Revision ID: 0004_session_tenant_active
Revises: 0003_jobs_system_policy
Create Date: 2026-09-20

``corebase_resolve_session`` (migration 0002) is the single deliberate
privileged read — it resolves a presented session token to its security
context. Originally it validated only the session row (revoked/expired).
Tenant soft-disable (``tenants.disabled_at``) therefore did not invalidate
already-issued sessions: a disabled tenant could keep operating through
existing credentials even though new logins were refused.

This forward revision replaces the function (same name, SAME return shape —
CREATE OR REPLACE compatible) so resolution additionally requires the owning
tenant to be active:

    JOIN tenants t ON t.id = s.tenant_id ... AND t.disabled_at IS NULL

Scope discipline:
- no table is touched; no grant is widened; no RLS policy changes;
- the function keeps its SECURITY DEFINER / pinned search_path posture;
- privilege posture is re-asserted explicitly (REVOKE from PUBLIC, GRANT to
  the runtime role only);
- fresh-logins enforcement lives in the authentication service; this closes
  the live-session gap for already-issued tokens.

Forward-only (§41): downgrade raises, as in every Phase 1 revision.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_session_tenant_active"
down_revision: str | None = "0003_jobs_system_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION corebase_resolve_session(p_token_hash text)
        RETURNS TABLE (
            session_id uuid,
            tenant_id uuid,
            user_id uuid,
            expires_at timestamp,
            revoked_at timestamp,
            method text
        )
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public
        AS $fn$
            SELECT s.id, s.tenant_id, s.user_id, s.expires_at, s.revoked_at, s.method
            FROM sessions s
            JOIN tenants t ON t.id = s.tenant_id
            WHERE s.token_hash = p_token_hash
              AND s.revoked_at IS NULL
              AND s.expires_at > now()
              AND t.disabled_at IS NULL
        $fn$
        """
    )
    # Re-assert the privilege posture explicitly (idempotent with OR REPLACE):
    # executable by the runtime role only, never by PUBLIC.
    op.execute("REVOKE ALL ON FUNCTION corebase_resolve_session(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION corebase_resolve_session(text) TO corebase_app")


def downgrade() -> None:
    # Forward-only discipline (§41): the foundation chain never destroys
    # schema objects or tenant data on downgrade.
    raise NotImplementedError("Phase 1 chain is forward-only (§41)")
