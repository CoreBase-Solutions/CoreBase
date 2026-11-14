# ADR-0012 — Approvals as a Phase 1 platform primitive

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §16.4)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

Human approval is needed by Purchase (Phase 4), automation rules (Phase 8), AI (HIGH/CRITICAL classes), and eventually tenant workflows. Building approvals per-consumer produces inconsistent semantics, uneven audit quality, and a security-sensitive primitive scattered across modules.

## Decision

Approvals are a **platform primitive delivered in Phase 1** (API-level; rich UI later):

- An approval carries: requester, checked permission, payload snapshot, policy (who may approve, segregation-of-duties constraints — requester ≠ approver — escalation, expiry), decision, and full audit trail.
- It is exposed as a service and as an automation/AI action type; Workflow (Phase 8) and AI runtime (Phase 9) consume it; they do not fork it.
- Approvals are auditable as first-class business state changes (INV-08).

## Consequences

One approval model with consistent audit and policy semantics across purchase, automation, and AI from the first real use. Accepts: the primitive must be designed carefully in Phase 0/1 (payload snapshotting, SoD rules), since retrofitting approval semantics onto existing flows is costly.

## Alternatives considered

Module-local approval implementations (rejected: duplicated security-sensitive logic, inconsistent audit). Deferring approvals to the automation phase (rejected: Purchase Phase 4 needs them; AI HIGH-class autonomy depends on them).
