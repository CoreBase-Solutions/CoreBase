# ADR-0021 — Party foundation model (identity, not role)

- **Status:** Accepted (2026-09-23)
- **Date:** 2026-09-23
- **Supersedes:** none
- **Superseded by:** none

## Context

ARCHITECTURE.md §7.2 promotes Party as a core business primitive, and every
future business module (CRM, Sales, Purchase, HR, industry packs) needs a
canonical counterparty identity. Modeling `customer` or `supplier` as the
fundamental entity fails the moment one real-world organization is both
(ADR-0007 §8.2 composition reality). Conversely, a "universal object" with
every conceivable attribute is a God Entity. The foundation needs the minimal
identity contract that lets modules project their own domain detail.

## Decision

1. **Party = real-world counterparty identity**, tenant-scoped, UUID-identified
   (house convention). A Party is a **person or an organization** — nothing
   else. Customer, supplier, vendor, patient, student, and employee are
   **roles or module-owned detail projections**, never Party subtypes.
2. **Subtypes:** `party_kind` discriminator (`person` | `organization`) with
   two one-column presence checks (`person_name`, `org_name`) and a CHECK
   ensuring exactly one is populated. No nullable field groups beyond this.
3. **Roles:** `party_roles` rows carry an extensible, typed role vocabulary.
   The foundation seeds only `contact` (used by CRM and any module reaching a
   human) — everything else is module/pack-contributed vocabulary via the
   module system. No industry nouns in the foundation schema.
4. **Identifiers:** `party_identifiers` (typed: tax number, registration
   number, external key…) with per-type unique scoping. Country-specific
   *interpretation* stays in country packs (ADR-0013); the foundation stores
   neutral data only.
5. **Relationships:** `party_relationships` (from/to party, typed relationship,
   effective interval) — generic semantics; industry-specific relationship
   types are data, not schema.
6. **No global Party directory.** A Party belongs to exactly one tenant; the
   same real-world entity may exist in many tenants. Cross-tenant directories
   would create a tenant-leak seam with no current consumer.
7. **No merge/dedup implementation.** The relationship design (stable UUIDs,
   no natural-key coupling) keeps a future merge possible (reserved audit
   event name `corebase.audit.party_merged`), but no merging, fuzzy matching,
   or dedup machinery exists in this phase.
8. **Lifecycle:** deactivation (`deactivated_at`) instead of deletion for
   referenced identities (ADR-0020 posture; reference-data lifecycle
   convention). Reactivation is allowed. Party identity is stable.
9. **Reachability:** contact points (email/phone/web/other + purpose) and
   neutral addresses attach to parties. Country formatting/validation stays
   behind `AddressFormatProvider` (ADR-0013).

## Consequences

One canonical identity per counterparty per tenant; roles compose freely
(the same organization can be customer, supplier, and partner simultaneously);
modules extend via owned detail tables referencing `party_id`. Accepts: role
vocabulary governance happens through the module system, and the same external
entity is stored once per tenant (no cross-tenant dedup — deliberate).

## Alternatives considered

- **Customer/Supplier as fundamental entities** (rejected: cannot represent
  one organization holding several roles; forces duplicate identity records).
- **Universal Party with every attribute** (rejected: God Entity; unbounded
  nullable columns; module semantics would leak into the foundation).
- **Tenant-level industry field driving party shape** (rejected: fails the
  Unknown Industry Test by construction — ADR-0014 already rejects it).
