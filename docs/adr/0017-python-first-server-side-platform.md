# ADR-0017 — Python-first server-side platform (supersedes ADR-0002 for server-side development)

- **Status:** Accepted (2026-09-18) — supersedes ADR-0002 **for server-side/platform development only**
- **Date:** 2026-09-18
- **Supersedes:** ADR-0002 (server-side portions: primary language/runtime, API framework, schema/validation library, DB access layer, jobs implementation language)
- **Superseded by:** none

## Context

ADR-0002 selected TypeScript 5 / Node 22 / NestJS / Drizzle as the full-stack standard when CoreBase was a single-language, small-team project. The owner has since directed that CoreBase become **Python-first** for the server-side platform: Platform Core, business modules, AI/automation/localization/integration runtimes, workers, and all backend services must be Python to the maximum technically sensible extent, while browser-side technology (the accepted React SPA path) remains TypeScript.

This decision arrives at Phase 0 — before any business module, production API surface, or database schema exists — which is the cheapest point it could ever arrive. Phase 0 consists of contracts, boundaries, and security foundations (ARCHITECTURE.md §33), all of which are language-portable definitions of intent, not behavior locked to a runtime.

ADR-0002's rejection of Python cited dynamic typing weakening contracts across many modules. That objection was correct for untyped Django/Frappe-era stacks and is addressed head-on by the modern typed stack selected below; it does not survive as a blocker for a strict-typing-first Python architecture.

## Decision

1. **Python 3.12+ is the primary server-side language** for Platform Core, backend APIs, domain logic, application services, ERP modules, module SDKs, Capability Registry, PolicyService, audit, tenant-aware services, Industry/Country Packs, automation, AI runtime and tools, integrations, connector framework, workers, reporting backend, and Studio/Signal backends.
2. **Stack (Phase 0 → Phase 1):**
   - **Pydantic v2** as the single source of truth for contracts (the Zod analogue): API schemas, event payloads, manifests, AI tool schemas. Strict models, closed enums, `extra="forbid"`.
   - **FastAPI** for the HTTP layer (Phase 1): OpenAPI 3.1 generated from Pydantic — preserves ADR-0006's "docs cannot drift" property.
   - **SQLAlchemy 2.x (typed) + Alembic** for persistence (Phase 1+): SQL-transparent migrations per module, preserving ADR-0002's "ERP teams must always see the SQL" concern, with raw-SQL escape hatches.
   - **PostgreSQL 16+ unchanged** — RLS tenancy, transactional outbox, JSONB, partitioning (ADR-0003 fully intact).
   - Background jobs behind the `TaskQueue` port; default implementation decided at Phase 1 (language-agnostic port per ADR-0005).
   - **pytest** (property tests via `hypothesis` where money/ledger semantics demand), **ruff** (format+lint), **mypy strict**, **pip-audit**, secret scanning.
3. **Frontend exception:** React 18 + Vite SPA remains TypeScript per ADR-0002; browser code is out of scope for this ADR. Module-UI contract objects (§21) remain declarative registrations consumed by the shell.
4. **Migration discipline:** the DISCOVER → UNDERSTAND → MAP → BASELINE → IMPLEMENT → PORT TESTS → VERIFY → MARK MIGRATED → REMOVE sequence is mandatory per component. No TypeScript backend implementation may be deleted until its Python replacement is `VERIFIED_EQUIVALENT` in `docs/migration/PYTHON_MIGRATION.md` and reviewed.
5. **Invariants are unaffected:** INV-01…INV-22 (§3) are language-independent. Boundary enforcement (INV-01/02/04/11) is re-proved by Python tooling (import-graph checks) replacing the never-implemented TypeScript boundary checker.

## Consequences

- One primary language for the entire server-side platform and future SDK; team alignment with Python skills; first-class AI/ML ecosystem alignment for the AI-native roadmap (§14).
- Strict typing is now an *enforced* property: mypy strict + Pydantic runtime validation at every boundary; `Any` and blanket ignores are review blockers. The ADR-0002 objection is thereby neutralized, but the discipline cost is real and permanent.
- ADR-0002 remains historically accepted and is preserved unmodified; this ADR governs server-side from acceptance onward. The shared-types-with-UI benefit is consciously traded away; the API contract becomes the single cross-language source of truth (OpenAPI from Pydantic; TS client generation later if needed).
- Node/TypeScript tooling at the repo root is retained only for frontend/build purposes until a future ADR retires it; no backend TypeScript may be added after acceptance.

## Alternatives considered

- **Retain TypeScript server-side (ADR-0002 as-is):** rejected by owner direction; also forfeits Python's data/AI ecosystem advantage for the AI-native ambition (§14–§15).
- **Django + Django ORM:** batteries-included but weaker fit for the ports-and-adapters, per-module-schema, RLS-centric design; admin monolith tendencies fight the extension-tier model. FastAPI + SQLAlchemy preserves the architecture with fewer framework impositions.
- **Go/Rust services:** contradicts the Python-first direction; introduces a second backend language the charter forbids in this migration.
- **Hybrid NestJS/Python split:** two backend runtimes doubles security surface and audit cost for a small team — the exact trade ADR-0007 rejected for extension mechanisms.
