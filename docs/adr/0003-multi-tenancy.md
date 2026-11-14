# ADR-0003 — Multi-tenancy: shared database with PostgreSQL RLS

- **Status:** Accepted (2026-09-17) — retained and strengthened for v1.0 (see ARCHITECTURE.md §12)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

CoreBase is multi-tenant SaaS. Isolation must be existential, database-enforced, and provable by tests; large enterprise tenants may later require stronger physical isolation without re-architecting.

## Decision

Single shared PostgreSQL database, shared schemas, hard row-level isolation via **PostgreSQL RLS**:

- Every tenant-owned row carries `tenant_id uuid NOT NULL`; RLS enabled **and forced** (also for the table owner).
- The API connects as `corebase_app` — a role with **no** `BYPASSRLS`. Migrations run as `corebase_migrator` (the only bypass path).
- Tenant is resolved from the authenticated principal, never from client input. Every transaction opens with `SET LOCAL app.tenant_id = $1`; missing context yields zero rows — **fail closed**.
- A minimal set of global tables (tenant registry, module catalog, platform admins) lives in the `platform` schema without RLS.
- **Company-level scoping** (legal entity, branch, department) is enforced by the authorization layer above RLS — see ADR-0008 for the company as the fiscal boundary.
- **Escape hatch, not built:** the `TenantContext` + connection-factory seam is the single change point for schema-per-tenant or database-per-tenant isolation for enterprise tenants.

## Consequences

Database-enforced isolation with SaaS economics; isolation provable by an automated cross-tenant attack suite. Accepts: shared-resource noise between tenants, and the constraint that every tenant table must be registered and lint-checked.

## Alternatives considered

Schema-per-tenant (breaks at hundreds of tenants: migration fan-out, catalog bloat). Database-per-tenant (heavy ops on day 1; retained as a deployment variant enabled by the seam above, per demand).
