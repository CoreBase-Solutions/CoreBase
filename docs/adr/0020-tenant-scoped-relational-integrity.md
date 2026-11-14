# ADR-0020 — Tenant-scoped relational integrity (composite foreign keys)

- **Status:** Accepted (2026-09-23)
- **Date:** 2026-09-23
- **Supersedes:** none
- **Superseded by:** none

## Context

PostgreSQL RLS (ADR-0003) is the tenant *access* boundary: every query is
fail-closed on `corebase.tenant_id`. But foreign keys are *integrity*
constraints, not access rules — a naive `child.parent_id → parent(id)` FK
does not structurally prevent a row in tenant A from referencing a parent row
belonging to tenant B if the reference is ever written by a path that bypasses
application discipline (raw SQL maintenance, bulk import, a future bug in the
app role's permissions, or third-party extension code in later phases).
Before Phase 2 grows a graph of business entities, the integrity convention
must be fixed so no naive tenant FK ever enters the schema.

## Decision

1. Every new tenant-owned table carries `tenant_id uuid NOT NULL` and RLS
   enabled **and forced**, exactly as Phase 1 (INV-03).
2. When a tenant-owned table references another tenant-owned row, the child
   carries `tenant_id` **and** the parent reference, and the foreign key is
   **composite**:

   ```
   parent: id, tenant_id, UNIQUE (id, tenant_id)
   child:  id, tenant_id, parent_id
   FK (child.parent_id, child.tenant_id) → parent (id, tenant_id)
   ```

   A child row can then only reference a parent **of its own tenant** — the
   constraint is structural, independent of RLS, roles, and application code.
3. New foundation rows referencing existing Phase 1 tenant entities
   (`companies`, `branches`) use the same pattern; the minimum additive
   forward change is `UNIQUE (id, tenant_id)` on those parent tables plus the
   composite FKs on the new children. Committed migrations 0001–0005 are not
   modified (ADR-0001; §2 of the Phase 2 directive).
4. Referencing **global** rows (`tenants.id`) keeps the single-column FK — the
   tenants registry is not tenant-scoped by definition, so there is no
   cross-tenant ambiguity to prevent.
5. Polymorphic `subject_type`/`subject_id` associations (the approvals
   pattern) are permitted only where generic infrastructure legitimately
   needs them; they are **not** a substitute for composite FKs on core
   business relationships.
6. Migration/invariant tooling gains a check so future tenant-owned tables
   cannot casually regress to naive single-column tenant FKs.
7. RLS remains the access boundary and the composite FKs the integrity
   boundary — the two layers are independent and both are attack-tested
   (cross-tenant insertion attempts must fail on the constraint even where
   RLS would also deny them).

## Consequences

Cross-tenant references become structurally impossible for the business-entity
graph rather than merely unauthorized. Accepts: every parent table needs
`UNIQUE (id, tenant_id)` (one extra index), and authors of new tables must
follow the convention — enforced by tooling, not memory.

## Alternatives considered

- **RLS alone** (rejected: FK is evaluated at constraint level; RLS is a
  query-time filter — the two protect different operations, and the prompt's
  threat model explicitly requires the second layer).
- **Triggers validating tenant membership** (rejected: redundant with a
  declarative composite FK, slower, and easier to get wrong).
- **Application-level checks only** (rejected: explicitly prohibited —
  "application code will check it" is not a tenant boundary).
