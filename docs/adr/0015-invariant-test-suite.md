# ADR-0015 — Invariant test suite as a release gate

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §3, §27)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

v0.1 stated security controls must be proven by tests, but only had a tenant-isolation suite. The v1.0 invariants (INV-01…INV-22) span boundaries the isolation suite doesn't cover: extension safety, AI policy, automation authority, fiscal effective-dating, ledger immutability, Zero Re-Entry. Invariants without mechanical proofs decay into slogans.

## Decision

1. Every invariant (ARCHITECTURE.md §3) is mapped to at least one of: an automated test, a lint/CI check, or — where not mechanically provable — an explicit review gate documented in the suite.
2. The **invariant suite is a dedicated CI project** and part of the definition of done for any PR touching boundaries, module contracts, AI, automation, or fiscal behavior.
3. A failing invariant test is a release blocker; waiving one requires a superseding ADR (per ADR-0001), never a silent skip.
4. The suite doubles as living documentation: each invariant's tests cite the enforcement and proof mechanisms from §3.

## Consequences

Security and extension claims stay evidence-backed as the system grows; regressions in isolation, policy, or fiscal behavior fail CI rather than reaching production. Accepts: CI time cost, and the ongoing work of keeping proofs in sync with invariants (a superseding ADR is required when an invariant changes — by design).

## Alternatives considered

Review-only enforcement (rejected: doesn't scale to 100 modules/50 countries; humans miss what tests catch). Per-team ad-hoc suites (rejected: uneven coverage, no single registry of proofs).
