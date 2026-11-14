# ADR-0016 — Marketplace posture: contracts first, no untrusted runtime code

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §22)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

The long-term vision includes a third-party ecosystem (industry packs, integrations, reports, automations, localization extensions). Building the marketplace now would be premature for a small team; but deferring all contracts would let early module decisions (manifest, permissions, versioning, data ownership) drift into marketplace-incompatible shapes that are expensive to fix later.

## Decision

1. **Contracts now, marketplace later.** Phase 0–1 fix the contracts third parties will eventually consume: module manifest (incl. tier classification, conflicts, permission declarations), `apiVersion` compatibility ranges, event schema versioning, deprecation policy, data-ownership and uninstall rules. No marketplace implementation.
2. **Marketplace opening is gated** on the §22.3 checklist: SDK + templates, signing & provenance (SLSA-style attestation), security review tiers, lifecycle tooling, upgrade test harness — all green before any third-party distribution.
3. **INV-20 stands**: no arbitrary untrusted runtime code execution to enable extensibility. Third-party extensions ship as reviewed, **signed builds** compiled like first-party modules. Any future proposal for an in-process plugin runtime must prove sandboxing, resource limits, and permission enforcement equivalent to INV-01/03/04/05/13 — the burden of proof is on the proposer, via ADR.
4. **Tenant consent (INV-13)** applies to every third-party install/upgrade permission diff; **data ownership** is explicit: extension-owned data exports before removal; core-referenced history is anonymized, never silently destroyed.

## Consequences

Early modules stay marketplace-compatible without extra work; the future marketplace becomes distribution and review process, not a new runtime. Accepts: third-party iteration speed is limited by the review/build model until (and unless) a sandboxed runtime is ever proven in an ADR.

## Alternatives considered

Marketplace-first with runtime plugin loading (rejected: INV-20, security surface, and small-team capacity). Never supporting third parties (rejected: contradicts the Business Operating System vision).
