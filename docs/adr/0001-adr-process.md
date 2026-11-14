# ADR-0001 — Architecture Decision Record process

- **Status:** Accepted (2026-09-17)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

CoreBase's architecture is documented in `docs/ARCHITECTURE.md` and evolves across years and possibly multiple maintainers. Informal changes to load-bearing decisions (tenancy, extension contracts, security model) would silently invalidate invariants and tests that depend on them.

## Decision

Adopt a lightweight Nygard-style ADR process: one numbered markdown file per decision in `docs/adr/`, statuses `Proposed → Accepted | Rejected | Superseded`, immutable once Accepted (changes require a superseding ADR). The architecture document references ADRs rather than duplicating rationale.

Any change to the following requires an ADR: architectural invariants (ARCHITECTURE.md §3), non-negotiable principles (§2), the extension contract model (§8–§11, §14–§16, §22), precedence rules (§25), and technology stack (§4).

## Consequences

- Architecture history is auditable; decisions carry their context.
- Slight process overhead per decision; mitigated by a short template (Context / Decision / Consequences / Alternatives).
- The invariant test suite (ADR-0015) is the enforcement backstop: a change that breaks an invariant fails CI even if the ADR step was skipped.

## Alternatives considered

Wiki-based decision logs (drifts from code); no formal process (silent drift — the failure mode this ADR exists to prevent).
