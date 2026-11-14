"""Phase 1 RLS hardening: pgcrypto, role grants, session resolver.

Revision ID: 0002_rls_hardening
Revises: 0001_phase1_foundation
Create Date: 2026-09-19

Closes the operational gaps of 0001 without rewriting it (§41 reviewable chain):

1. ``CREATE EXTENSION pgcrypto`` — declared trusted by 0001 but created by no
   revision. Extensions are idempotent; created here under the migrator.

2. Runtime role UPDATE grants on ``tenants`` (soft-disable lifecycle) and
   ``sessions`` (revocation) — 0001 granted DML only on TENANT_TABLES.

3. ``tenants`` registry posture (ADR-0003: global platform tables live
   outside RLS scoping): RLS ENABLED (not forced) with a read-only policy for
   the runtime role. The registry (slug → id resolution for login) is not
   tenant-confidential data; tenant rows are mutable ONLY through the
   migrator. The runtime role can never mint or alter tenants.

4. ``corebase_resolve_session`` — the one deliberate, narrowly-scoped
   privileged path that makes login possible under forced-RLS. Session lookup
   happens BEFORE any tenant context exists (the session row itself is what
   proves the tenant), so it cannot be RLS-scoped. The function is SECURITY
   DEFINER, owned by the migrator, takes a SHA-256 token hash, and returns
   only the matching live session's own scope (session/tenant/user ids and
   expiry). Nothing else is exposed; a wrong hash returns zero rows and fails
   closed. Tokens are 256-bit random; the raw value never touches the DB.

5. Platform bootstrap tenant row — seeded here so the system starts usable
   without any superuser seeding step (provisioning of REAL tenants runs
   exclusively through the explicit maintenance path, corebase_core.bootstrap).

6. Role passwords are intentionally NOT restated here: PostgreSQL 16 restricts
   ALTER ROLE to roles holding CREATEROLE + ADMIN OPTION on the target, and
   the migrator deliberately holds neither. Role/credential lifecycle belongs
   to the cluster bootstrap (docker/postgres/init, test harness).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_rls_hardening"
down_revision: str | None = "0001_phase1_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: The single platform-owned bootstrap tenant (slug is the provisioning key).
BOOTSTRAP_SLUG = "platform"


def upgrade() -> None:
    # 1. pgcrypto — gen_random_uuid() support (0001 declared it trusted).
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    # 2. Runtime role needs UPDATE on the two system-lifecycle tables.
    op.execute("GRANT UPDATE ON tenants TO corebase_app")
    op.execute("GRANT UPDATE ON sessions TO corebase_app")

    # 3. tenants registry: readable by the app role, mutable only by migrator.
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_registry_read ON tenants
        FOR SELECT TO corebase_app
        USING (true)
        """
    )

    # 4. Login resolver — the ONLY security-definer privileged path (§52).
    op.execute(
        """
        CREATE FUNCTION corebase_resolve_session(p_token_hash text)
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
            WHERE s.token_hash = p_token_hash
              AND s.revoked_at IS NULL
              AND s.expires_at > now()
        $fn$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION corebase_resolve_session(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION corebase_resolve_session(text) TO corebase_app")

    # 5. Platform bootstrap tenant row.
    op.execute(
        f"INSERT INTO tenants (id, name, slug) VALUES (gen_random_uuid(),"
        f" 'CoreBase Platform', '{BOOTSTRAP_SLUG}') ON CONFLICT (slug) DO NOTHING"
    )
    # NOTE (role management): since PostgreSQL 16, ALTER ROLE on a role you do
    # not own requires CREATEROLE + ADMIN OPTION on that role — the migrator
    # deliberately holds neither (least privilege; role lifecycle belongs to
    # cluster bootstrap, not to schema migrations). Dev credentials are
    # guaranteed by the bootstrap that creates the roles
    # (docker/postgres/init + test harness).


def downgrade() -> None:
    # Forward-only discipline (§41): the foundation chain never destroys
    # schema objects or tenant data on downgrade.
    raise NotImplementedError("Phase 1 chain is forward-only (§41)")
