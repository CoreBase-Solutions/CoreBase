# ADR-0002 — Technology stack

- **Status:** Accepted (2026-09-17) — retained unchanged for v1.0 (see ARCHITECTURE.md §4)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

A small engineering team must deliver a multi-tenant ERP-class platform with strong module contracts, a rich UI, reporting, and long-term maintainability. Stack choice is expensive to reverse once many modules exist.

## Decision

- **TypeScript 5 on Node.js 22 LTS** — one language across API, jobs, UI, tooling; shared types are the backbone of module contracts and the future SDK; strong hiring pool in Azerbaijan.
- **NestJS** — DI, guards, interceptors map 1:1 onto the PolicyService/audit choke points and the module system.
- **Zod** — single source of truth for API, event, manifest, and AI tool schemas; generates OpenAPI.
- **PostgreSQL 16+** — RLS tenancy, transactional outbox, JSONB, partitioning, LISTEN/NOTIFY in one system.
- **Drizzle ORM + drizzle-kit SQL migrations** — SQL-transparent; ERP teams must always see the SQL.
- **pg-boss behind a `TaskQueue` port** — jobs enqueue in the same DB transaction as business changes; swappable later.
- **React 18 + Vite SPA** (TanStack Router/Query, Tailwind, shadcn/ui) — API-first: the UI is just another API client.
- **Vitest, Testcontainers, Supertest, Playwright** — real-Postgres integration tests are mandatory (RLS cannot be tested with mocks).

## Consequences

One deployable image, one language, fast iteration. Accepts: Node's single-threaded CPU limits (mitigated by worker processes and extraction seams), and the discipline required to keep TypeScript strictness meaningful across a growing module set.

## Alternatives considered

.NET/C# and Spring (excellent runtimes; slower iteration for a small team and duplicated types vs. the UI). Python/Django, Frappe (fast start; dynamic typing weakens module contracts and refactoring safety across many modules). Go (great services; weak ERP/reporting ecosystem; no shared types with a rich UI).

Re-evaluation triggers are codified in ARCHITECTURE.md §4.4; absent those triggers, stability wins.
