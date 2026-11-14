# ADR-0005 — Domain events: in-process bus + transactional outbox

- **Status:** Accepted (2026-09-17) — retained for v1.0 (see ARCHITECTURE.md §17)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

Modules must integrate without cross-schema coupling, and every later capability (automation, webhooks, AI, Signal, analytics) needs the same event substrate. Dual-write bugs (business change committed, event lost) are the classic failure of event-driven systems.

## Decision

- Services emit **typed domain events**; payload schemas are Zod, versioned with the event name; breaking payload changes are new event versions with a deprecation window.
- Two delivery planes:
  1. **In-process bus** — same-process subscribers within the same request, for synchronous consistency.
  2. **Transactional outbox** — event rows committed **in the same PostgreSQL transaction** as the business change; a dispatcher delivers to async consumers (jobs, webhooks, automation, Signal) with retries and dead-lettering.
- Event envelope carries `id, name, version, tenant_id, company_id, occurred_at, actor (user|service|ai|system), correlation_id, payload` — actor and correlation support audit and AI governance (§15.4).
- Delivery semantics: at-least-once; consumers must be idempotent; per-aggregate ordering where needed; no global ordering.
- Jobs run on **pg-boss behind a `TaskQueue` port**, so job enqueue can share the business transaction; the port allows a BullMQ/SQS swap later.

## Consequences

One substrate feeds modules, automation, integrations, AI, and Signal — and it survives service extraction unchanged. Accepts: outbox dispatch lag as an SLO-tracked metric, and idempotency discipline on every consumer.

## Alternatives considered

Kafka/event-streaming on day 1 (rejected: infrastructure cost without need; the outbox → external-stream seam remains open). Dual-write without outbox (rejected: correctness).
