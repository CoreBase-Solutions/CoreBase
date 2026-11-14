# ADR-0004 — Module system: npm-package modules, DB-tracked install state, no untrusted dynamic loading

- **Status:** Accepted (2026-09-17) — extended by ADR-0007/0009 for v1.0 (see ARCHITECTURE.md §8)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

CoreBase must be extensible (modules, industry packs, country packs, tenant customizations, eventually marketplace) without a "God Core" and without arbitrary untrusted runtime code execution.

## Decision

- Modules are **npm packages in the monorepo** (first-party in v1) with a `corebase.module.json` manifest declaring dependencies (SemVer, DAG, no cycles), permissions, and contributions (routes, migrations, events, tasks, settings, i18n, UI — and from v1.0: AI tools, automation, localization, capability metadata).
- Per-tenant install state is tracked in the DB (`module_installations`); the registry enables/disables compiled-in modules per tenant.
- Lifecycle: validate → resolve DAG → conflicts → **permission-diff consent (ADR-0007/INV-13)** → transactional migrations in dependency order → register contributions → installed → enabled. Disable deactivates surfaces and keeps data; uninstall is explicit and data-retention-guarded.
- **Boundary rules (lint-enforced):** modules import only `@corebase/platform` and other modules' `public-api.ts`; each module owns its PostgreSQL schema; no cross-schema FKs; cross-module reads go through owning services or events.
- **No dynamic loading of untrusted code** — v1 ships curated first-party modules; third-party marketplace modules come later as reviewed, signed builds (ADR-0016). This rule is permanent absent an ADR proving sandboxing equivalence (ARCHITECTURE.md §22.4, INV-20).

## Consequences

Uniform extension mechanism for all tiers; boundaries enforced by tooling. Accepts: a build/compile step for every extension (no hot-loading), which is the deliberate price of the security posture.

## Alternatives considered

Runtime plugin loading (rejected: untrusted-code risk, INV-20). A second, "lighter" extension mechanism for small customizations (rejected in favor of tier-5 Studio metadata, ADR-0007 — one mechanism, not two).
