# ADR-0008 — Company-level fiscal resolution and multi-country tenancy

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §11.2, §12.2)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

v0.1 implied tenant-level localization. Real customers operate legal entities in multiple countries with different tax, e-document, and reporting regimes. Fiscal behavior bound at tenant level cannot represent this without core forks or tenant splits.

## Decision

- The **legal company** is the fiscal boundary: tax id, base currency, books, and exactly one primary **country-pack binding** (plus optional secondary profiles for defined domains).
- The tenant installs the **union** of country packs its companies need; fiscal behavior resolves per company at runtime through the localization ports (ADR-0013).
- **User locale, currency display, and date formats remain user-level preferences** — presentation is deliberately separated from fiscal computation.
- Every request/job/event carries an explicit **acting company context**; cross-company access requires explicitly granted permissions (INV-15). Cross-company documents (intercompany sales/loans) are first-class flows, designed with Finance/Accounting (Phases 6–7), not improvised.
- Fiscal rules are effective-dated and versioned; documents snapshot the rules applied (INV-22).

## Consequences

One tenant can run AZ + DE + AE companies natively; adding a country pack changes no core code. Accepts: every tenant-owned business row carries `company_id` (where meaningful), and company context must be threaded through jobs/events/AI — enforced by INV-14 and the isolation suite.

## Alternatives considered

Tenant-level localization (rejected: cannot represent multi-country groups without tenant explosion). Per-branch fiscal binding (rejected: branches are operational, not legal, units; mixing legal and operational scoping breaks tax reporting).
