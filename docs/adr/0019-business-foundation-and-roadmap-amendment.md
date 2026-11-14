# ADR-0019 — Business Foundation introduction and roadmap amendment

- **Status:** Accepted (2026-09-23)
- **Date:** 2026-09-23
- **Supersedes:** none (amends the §30 phase *sequencing* of ARCHITECTURE.md v1.0; does not alter its invariants)
- **Superseded by:** none

## Context

ARCHITECTURE.md v1.0 §30 scheduled "Phase 2 — CRM" and listed CRM companies as
"companies (as Party extension)". Repository analysis during Phase 2 discovery
showed that no earlier phase actually delivers the promoted §7.2 primitives
(Party, Address, NumberSeries/UoM persistence, Money persistence mapping) that
CRM — and every later business module — presupposes. Building CRM first would
force Party identity to be invented inside CRM and retro-fitted into Sales,
Purchase, and Finance afterwards, re-creating exactly the cross-module
copy-paste this architecture prohibits (§6.2, §7).

The dependency-ordered scope for Phase 2 is therefore:

> **Phase 2 — Business Foundation & Extension Platform**: the smallest
> industry-neutral, country-neutral set of business primitives (Party,
> reachability, numbering, Money persistence, Unit of Measure) plus the
> tenant-safe relational-integrity convention, with no CRM/domain features.

CRM becomes the first standard business module phase **after** the foundation.

## Decision

1. A new **Business Foundation** layer exists between Platform Core and
   Standard Business Modules. Its dependency direction (ADR-0020) and its
   Party model (ADR-0021) are specified in their own ADRs.
2. Foundation delivers only: Party identity + roles/identifiers/relationships,
   contact points and neutral addresses, per-company number series, the
   `NUMERIC(20,6)` + ISO-code Money persistence mapping for the *existing*
   `Money` value object, an explicit-conversion Unit of Measure registry, and
   the composite tenant-scoped foreign-key convention.
3. Foundation holds **no** CRM semantics (leads, deals, activities), **no**
   industry vocabulary, **no** country fiscal logic, **no** pricing/entitlement
   logic, and **no** AI-provider coupling. Studio metadata, the document
   lifecycle contract, party merge/dedup, and attachment associations are
   design seams only.
4. Foundation is a separate Python package (`corebase_business_foundation`)
   so Platform Core does not depend on it and boundary scanning can enforce
   the direction mechanically.
5. This amendment is an **additive architectural evolution based on discovered
   dependency ordering**, not a correction of a wrong decision: the v1.0
   roadmap was written before the Phase 1 implementation demonstrated where
   the promotion gap sat. Historical documents are not rewritten (ADR-0001).

## Consequences

Every future business module starts from shared, typed, tenant-safe primitives
instead of inventing counterparties and numbering per module. Accepts: one
additional layer to keep industry-neutral (enforced by the boundary checker),
and a short delay to CRM that is repaid by not retrofitting Party into it.

## Alternatives considered

- **Build CRM as scheduled** (rejected: would entrench Party/numbering inside
  CRM and force cross-module re-entry — the failure mode §6.2 exists to
  prevent).
- **Promote Party into `corebase_core`** (rejected: §6.4 core admission test —
  business primitives are not platform mechanisms; a package boundary keeps
  the Core small and keeps enforcement mechanical).
