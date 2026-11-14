"""Phase 1 hardening: web-shell CSRF token storage + jobs scope documentation.

Revision ID: 0005_csrf_and_jobs_scope
Revises: 0004_session_tenant_active
Create Date: 2026-09-21

Two narrowly-scoped forward changes:

1. ``sessions.csrf_token_hash`` (H-02): nullable SHA-256 hash of the current
   web-shell CSRF token for that session. Server-side session-bound storage:
   the raw token is never persisted, only rendered once into server-generated
   forms; a token is valid only for the session that issued it; re-login
   (fresh session) rotates it. Nullable — Bearer-only sessions never need a
   token, and the column is written only by the web surface.

2. ``jobs.company_id`` / ``jobs.branch_id`` scope documentation (H-08): these
   columns are an INTENTIONALLY DENORMALIZED execution scope, not relational
   references — jobs may target a company that is deleted (or imported later)
   while the job record must remain claimable and auditable for retry/forensics.
   Adding FKs would change deletion semantics (company deletion would fail or
   cascade into the job queue) for no integrity gain: the worker never uses
   these ids for authorization — tenant context is re-derived from
   ``jobs.tenant_id`` (RLS, migration 0003) at execution time. The decision is
   recorded here as migration-commented documentation; no table definition
   changes.

No data is touched; no grant changes; RLS is unaffected. Forward-only (§41).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_csrf_and_jobs_scope"
down_revision: str | None = "0004_session_tenant_active"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Session-bound CSRF token (H-02). Nullable: only web sessions carry one.
    op.add_column(
        "sessions",
        sa.Column("csrf_token_hash", sa.String(64), nullable=True),
    )
    # Lookup is always by session primary key; no index needed.

    # 2. H-08 decision record (documented, non-executing): jobs.company_id and
    # jobs.branch_id are intentionally denormalized execution-scope hints.
    # See module docstring. An RLS/trigger invariant is deliberately NOT added:
    # jobs may legitimately reference already-deleted companies/branches (the
    # scope ids are only ever used to route execution, never for authority).
    op.execute(
        "COMMENT ON COLUMN jobs.company_id IS 'Denormalized execution-scope hint "
        "(H-08): NOT a FK by design — jobs may outlive the referenced company; "
        "authority derives from tenant_id via RLS (migration 0003), never from "
        "this column.'"
    )
    op.execute(
        "COMMENT ON COLUMN jobs.branch_id IS 'Denormalized execution-scope hint "
        "(H-08): NOT a FK by design — jobs may outlive the referenced branch; "
        "authority derives from tenant_id via RLS (migration 0003), never from "
        "this column.'"
    )


def downgrade() -> None:
    # Forward-only discipline (§41): the foundation chain never destroys
    # schema objects or tenant data on downgrade.
    raise NotImplementedError("Phase 1 chain is forward-only (§41)")
