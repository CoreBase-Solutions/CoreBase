# ADR-0006 — API style: REST, versioned in path, OpenAPI from Zod

- **Status:** Accepted (2026-09-17) — retained for v1.0 (see ARCHITECTURE.md §18)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

The API is the product surface for the SPA, customer integrations, future marketplace apps, and AI tooling. Contract drift between docs and code is a chronic failure mode; breaking changes across many installed tenants are expensive.

## Decision

- **REST, versioned in the path** (`/api/v1`): additive changes only within a version; new contract = `/api/v2`. Deprecation follows announce → sunset header → removal at major version.
- Conventions: cursor pagination; allow-listed filtering/sorting; RFC 9457 `problem+json` errors with stable codes; optimistic locking via `version`; `Idempotency-Key` on POST/PATCH (24h); tiered rate limits; OpenAPI 3.1 **generated from Zod schemas** and served interactively.
- AuthN: session cookie (web) or scoped API key / service token (Bearer). Tenant derived server-side, always. API keys carry permission scopes, not blanket access.
- GraphQL and per-module bespoke protocols are out of scope for the public surface (module UIs use internal service APIs, not the public REST surface, where appropriate).

## Consequences

Docs cannot drift from code; a uniform, testable API surface; authz matrices (§13.3) generated against OpenAPI operations. Accepts: REST's flexibility limits for highly nested reads (mitigated by read models, §20).

## Alternatives considered

GraphQL (rejected for v1: authz-per-field complexity, caching cost, and a second contract system to keep secure; revisit via ADR if partner-integration demand materializes). gRPC internally (unnecessary within a monolith; becomes relevant only at service extraction).
