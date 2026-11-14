# ADR-0014 — Industry Extension Framework and the Unknown Industry Test

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §9, §27, §30 Phases 0–1 and 11)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

The vision requires that an industry the architects never anticipated be supportable **without modifying the Platform Core**. A claim like this, without a mechanism and a proof, is marketing — the quality bar demands a boundary, a contract, and a test.

## Decision

1. Industry packs are tier-3 modules (ADR-0007) that contribute entities, document types (via the core Document state-machine contract), workflows, workspaces, AI tools, reports, and — where a standard module publishes a provider port — service specializations (e.g., batch/expiry stock valuation for healthcare).
2. Industry packs **compose with** standard modules through declared ports; they never fork them. Needs that don't fit a port are signals to evolve the standard module contract via ADR, or candidates for graduation to core primitives when ≥3 packs need them (§9.4).
3. **The Unknown Industry Test is validated at two distinct levels, which are not contradictory:**
   - **Phase 0–1 — mechanism proven:** the fixture/reference industry pack (test-grade, e.g., field services) ships as part of the contract-test tooling and proves the *testing mechanism*: a fixture pack installs, registers entities/workflows/AI tools/UI, and operates with **zero Platform Core modifications**, using scaffolding-level platform capabilities.
   - **Phase 11 — full end-to-end validation:** the same test is executed again against the **mature platform** (real module system, consent flow, capability registry, AI tool registration, UI shell) and its exit criterion is the Unknown Industry Test demonstrated end-to-end with zero core changes.
   The Phase 0–1 test validates the contract machinery early; Phase 11 validates the framework against production-grade platform capabilities before any real industry pack ships (Phase 12+).
4. Industry packs carry no country logic; fiscal behavior composes from country packs, with precedence resolved per ADR-0007/§25.

## Consequences

Industry coverage becomes an ecosystem property, not a core roadmap item; N industries cost N packs, not N core forks. Accepts: some industry requirements will force standard-module contract evolution — that is the intended pressure valve, routed through ADRs.

## Alternatives considered

Industries as core feature flags (rejected: core bloat, INV-01 violation). A finite industry list modeled in core (rejected: fails the Unknown Industry Test by construction).
