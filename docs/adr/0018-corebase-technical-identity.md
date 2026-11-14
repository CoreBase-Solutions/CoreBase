# ADR-0018 — CoreBase technical identity, commercial deferral & release governance

- **Status:** Accepted (2026-09-21)
- **Date:** 2026-09-21
- **Supersedes:** none — this is the platform's first and only technical-identity decision
- **Superseded by:** none

## Context

The platform has been built from Phase 0 onward under the name **CoreBase** (Python
namespace `corebase` / `corebase_*`, environment prefix `COREBASE_*`, dev database
`corebase` with roles `corebase_app` / `corebase_migrator`). Phase 1 (the Platform
Core runtime: tenancy, identity, policy, audit, modules, events, jobs, approvals,
storage, settings, API + web shell) is pre-data and pre-consumer: the Alembic chain
(0001–0005) has never been applied outside ephemeral test clusters and the dev compose
database; no released artifacts, production deployment, or external consumers exist
(repository evidence: `docs/migration/PHASE_1_LEDGER.md` §1).

Before any commit of Phase 1, the owner confirmed the canonical product/technical
identity so that the repository records one truthful identity story:

- Product / technical identity: **CoreBase**
- Technical namespace: `corebase` (`corebase_*` Python packages, `corebase.<segment>`
  manifest module names, `corebase.<…>` permission keys and audit event names)
- Environment / configuration prefix: `COREBASE_*`
- Final customer-facing commercial product name: **TBD — not decided**

These concepts must remain distinct. The future commercial product may receive a
different name later; domain contracts, APIs, and persisted business data must not be
bound to the technical identity more than the Phase 1 foundation requires.

Phase 1 is the last cheap moment to fix identity: no persisted data, no external
consumers, no released artifacts exist yet. ADR-0001 historical immutability applies
to ADRs 0001–0017 and ARCHITECTURE v1.0: their CoreBase references remain historically
truthful and are not rewritten.

## Decision

1. **Identity.** Technical identity = CoreBase; technical namespace = `corebase`;
   environment prefix = `COREBASE_*`; dev database `corebase` with roles
   `corebase_app` / `corebase_migrator` and the RLS tenant-context GUC
   `corebase.tenant_id` served by the SECURITY DEFINER resolver
   `corebase_resolve_session`. The final commercial product name remains TBD; no name
   may be invented or assumed. No publisher/company identity is asserted by this
   technical decision; repository metadata stays publisher-neutral.
2. **Namespace scope.** All active technical surfaces carry the `corebase` namespace:
   Python packages (`corebase_*`), imports, manifest module-name namespace
   (`corebase.<segment>`), permission-key namespace convention (`corebase.<…>`),
   audit event/action names (`corebase.audit.*`), session cookie (`corebase_session`),
   API metadata (`CoreBase Platform Core API`), tooling identifiers, dev database and
   container/volume names, and current documentation. Historical documents (ADRs
   0001–0017, ARCHITECTURE v1.0, the Phase 0 migration ledger) and Git history are not
   rewritten.
3. **Database identity consistency (pre-data).** Because the Phase 1 migration chain
   and all database identifiers are new, uncommitted, and never applied outside
   ephemeral test clusters and the dev compose database, the full database/security
   trust chain carries the `corebase` identifiers from birth: roles
   `corebase_app` (NOBYPASSRLS runtime) / `corebase_migrator` (the only BYPASSRLS
   path), credential `corebase_dev` (dev-only), GUC `corebase.tenant_id`, resolver
   `corebase_resolve_session`. No compatibility shim exists for any other name —
   there is no deployed or external contract to preserve, and a dual-definition alias
   would be a configuration-confusion hazard.
4. **No blind replace.** Every name occurrence is classified before modification;
   historical documents and `security_review_artifacts/` (untracked review evidence)
   are not rewritten. Content preservation outranks name similarity: Phase 1
   functionality is preserved in full regardless of the temporary names it may have
   carried during development.
5. **Commercial scope deferral.** Pricing, billing, payment processing, checkout, and
   entitlement engines are explicitly deferred (not merely unbuilt): no pricing model,
   no amounts, no price books, no payment provider wiring. Future commercialization
   attaches through ports/adapters; a future Commercial Account/Agreement →
   Subscription/License → Entitlement chain must compose with tenancy and module
   lifecycle **without** redesigning Platform Core.
6. **Entitlement ≠ authorization (standing security invariant).** Commercial entitlement
   answers "has this tenant acquired access?"; PolicyService alone answers "may this
   actor perform this action?". Purchase, subscription, or license must never grant
   RBAC permissions, bypass PolicyService, PostgreSQL RLS, approvals, or AuditService.
   Module lifecycle states (registered / available / entitled / installed / enabled /
   consented / authorized / visible) remain distinct — no single boolean collapses them.
7. **Release governance.** The platform follows an Odoo-like lifecycle: approximately
   one major platform release per year (v1.x → v2.x → …), plus minor, patch, and
   security releases as needed. Annual majors are evolutionary releases of the same
   platform — never separate products/codebases. Semantic platform versioning
   (MAJOR.MINOR.PATCH) is the readiness model; **platform version ≠ API version** — an
   annual major release does not automatically increment `/api/vN`; API majors appear
   only for genuinely incompatible contract changes. No calendar years in core logic.
8. **Upgrade safety (standing invariants).** Supported upgrades preserve tenant data;
   never destroy/cross tenant boundaries, weaken RLS, grant BYPASSRLS, bypass
   PolicyService/approvals/audit, or auto-grant new privileged capabilities on upgrade.
   Alembic migration chains are the controlled-evolution mechanism; upgrades are
   testable (old → migrate → new → validate) and must not assume destructive
   reinstallation.

## Consequences

- Active code, tests, manifests, fixtures, dev configuration, and current
  documentation consistently say `corebase`; historical records remain historically
  accurate. The repository tells exactly one identity story: CoreBase, from Phase 0
  through Phase 1 and onward.
- The Phase 1 exit gates, invariant suite (ADR-0015), and ADR governance (ADR-0001)
  are unaffected and remain the acceptance authority.
- Commercial strategy freedom is preserved: per-module, per-seat, per-tenant, tiered,
  usage-based, hybrid, or custom-agreement pricing all remain architecturally possible;
  none is assumed in code.
- Release/upgrade readiness is structural (migration chains, version seams) rather than
  a built upgrade-management system, which stays out of Phase 1 scope (YAGNI).
- Future packages, modules, Industry Packs, Country Packs, and tooling take CoreBase
  namespaces; no rename governance for the technical identity is expected again unless
  a genuinely external contract forces one — and then only via a new ADR with a full
  deployment/provisioning strategy and security regression proof.

## Alternatives considered

- **Rename the technical identity now** (e.g. to a different working name before
  commit): rejected — CoreBase is the name used by the committed Phase 0 baseline
  (ADRs 0001–0017, ARCHITECTURE v1.0, tooling), the repository path, and the remote;
  renaming would create an artificial CoreBase → X → CoreBase-style churn story and
  invalidate committed documentation for no functional gain.
- **Keep different names for publisher and product:** rejected for this decision — the
  task is the technical identity; no publisher/company identity is invented here, and
  repository metadata remains publisher-neutral.
- **Rename historical documents too:** rejected — violates ADR-0001 immutability
  (historical truthfulness); creates false history.
- **Rename the GitHub repository / local folder automatically:** rejected — external,
  manual follow-ups; origin/main must not break.
- **Ship entitlement/licensing seams now "to be safe":** rejected (YAGNI) — the only
  seam required is the already-accepted separation of module lifecycle states and
  PolicyService; a future ADR decides the commercial model.
