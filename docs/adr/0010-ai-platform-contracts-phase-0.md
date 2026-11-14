# ADR-0010 — AI platform contracts in Phase 0 (features later)

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §14–§15, §30, §33)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

v0.1 scheduled the "AI foundation" at Phase 10. Retaining that sequencing would let modules, permissions, and events accrete without AI-compatible contracts, forcing expensive retrofitting and — worse — risking AI being bolted on as a security exception. Conversely, building AI features early would violate the roadmap discipline of a small team.

## Decision

Phase 0 delivers **AI contracts, boundaries, and security models only** — no features, no provider integration:

- `AIProviderPort` (LLM/embeddings/extraction) with adapter selection by configuration; provider SDK types never leak past the port.
- **Tool registration schema**: tools registered from module manifests/capability metadata, each declaring required permissions and a risk class (ADR-0011).
- **AI actor model**: AI is an actor (`type: "ai"`) with explicit, revocable, least-privilege role assignments; every AI action passes PolicyService (INV-05); AI has no direct DB credentials.
- **AI audit record schema** (§15.4): actor, provider, model, tool, authorization decision, approval, correlation id, affected resources, cost/tokens, input digest.
- Context broker rules: context assembly only from resources the AI actor is authorized to read, tenant+company scoped, provenance recorded.

Actual AI capabilities (L1 copilot, extraction, NL analytics) begin at Phase 9 per the refactored roadmap (§30).

## Consequences

All modules built from Phase 1 onward can register AI tools safely from day one; AI later arrives as a consumer of existing, policy-checked contracts instead of a parallel privileged path. Accepts: contract churn risk if AI needs evolve — mitigated by keeping Phase 0 contracts minimal and versioned.

## Alternatives considered

Keep AI at Phase 10 (rejected: contract retrofit cost and security-exception risk). Build AI features in Phase 0 (rejected: violates incremental delivery for a small team; no customers need AI before the ERP works).
