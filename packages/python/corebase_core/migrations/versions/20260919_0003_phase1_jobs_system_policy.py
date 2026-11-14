"""Phase 1 RLS refinement: system-jobs exemption for the jobs table.

Revision ID: 0003_jobs_system_policy
Revises: 0002_rls_hardening
Create Date: 2026-09-19

The scheduler (corebase_core.jobs) claims due jobs per tenant scope, but the
platform also runs SYSTEM jobs (``tenant_id IS NULL`` — infrastructure-level,
never tenant data). Under the blanket ``tenant_isolation`` policy from 0001,
NULL tenant_id rows can never match any tenant predicate, so system jobs would
be unreachable by ANY session — including the platform itself.

This revision REPLACES the jobs policy with one that treats NULL tenant_id as
platform scope:

- USING: ``tenant_id = current tenant`` OR ``tenant_id IS NULL`` — a session
  scoped to tenant A sees A's jobs plus system jobs; a context-less session
  sees ONLY system jobs (fail-closed for tenant data is preserved).
- WITH CHECK: every INSERT requires a concrete tenant context matching the
  row's tenant_id. A context-less session (``current_setting`` → NULL) can
  therefore READ system jobs but can NEVER INSERT them — the ``NULL = NULL``
  predicate is not true, so RLS fails the write (fail closed). Likewise a
  tenant-scoped session may not insert NULL-tenant rows.

SYSTEM-JOB CONTRACT (authoritative): ``tenant_id IS NULL`` jobs are
infrastructure-level rows written exclusively through the privileged
maintenance path (``maintenance_session`` / migrator role — see db.py §52).
The runtime role cannot create them — this is deliberate least privilege, not
a defect: no runtime request handler has any reason to enqueue an unscoped
job. Runtime code enqueues only tenant-scoped jobs (``TaskQueue.enqueue``
with the caller's tenant id); claiming/running system jobs context-less is
allowed by the USING clause above.

Nothing else changes: no grants are widened, no other table is touched, the
runtime role still holds no BYPASSRLS, and audit_log stays strictly
tenant-isolated with its append-only trigger.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_jobs_system_policy"
down_revision: str | None = "0002_rls_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON jobs")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON jobs
        USING (
            tenant_id IS NULL
            OR tenant_id = NULLIF(
                current_setting('corebase.tenant_id', true), ''
            )::uuid
        )
        WITH CHECK (
            tenant_id = NULLIF(
                current_setting('corebase.tenant_id', true), ''
            )::uuid
        )
        """
    )


def downgrade() -> None:
    # Forward-only discipline (§41): the foundation chain never destroys
    # schema objects or tenant data on downgrade.
    raise NotImplementedError("Phase 1 chain is forward-only (§41)")
