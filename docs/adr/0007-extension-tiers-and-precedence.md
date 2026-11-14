# ADR-0007 — Extension tiers and precedence rules

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §8, §25)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

The v0.1 module system knew one kind of module. The long-term vision requires industry packs, country packs, tenant customizations, and marketplace extensions. Without a formal taxonomy and precedence rules, layer interactions (industry × country × tenant override × core default) become undefined behavior — untestable and unupgradeable at 100 modules × 50 countries.

## Decision

1. **Six extension tiers**, all using the same module contract: Platform Core → Standard Business Modules → Industry Packs → Country/Localization Packs → Tenant Customizations (Studio metadata) → Marketplace Extensions.
2. **One mechanism, not two**: any tier-3+ extension is a module with a manifest; tenant customizations are Studio metadata, not code. No parallel extension systems.
3. **Declared conflicts**: manifests declare `conflicts[]`; validation happens at install/upgrade, failing loudly rather than silently composing.
4. **Deterministic precedence** (ARCHITECTURE.md §25): security/authorization — PolicyService is final, most restrictive wins; fiscal/legal — country pack wins over industry/module defaults; domain behavior — industry pack wins over standard-module defaults via declared provider ports, never by patching internals; tenant customization — presentation/workflow/validation only, never security or fiscal computation; presentation — user/tenant preference last.
5. **Composition is inspectable**: an effective-configuration resolver produces an explainable per-tenant composition report; silent shadowing is a defect. Upgrades run composition validation before activation.
6. **Consent on permission changes** (INV-13): install/upgrade presents a permission diff requiring explicit tenant-admin consent.

## Consequences

Composable without combinatorial chaos; the Unknown Industry Test becomes a contract test (a fixture pack must install with zero core changes). Accepts: pack authors must express variance through provider ports rather than overrides, which sometimes requires evolving standard-module contracts via ADR.

## Alternatives considered

Free-for-all override system (rejected: precedence undefined, upgrades unsafe). Separate lightweight "plugin" API for packs (rejected: two mechanisms = two security surfaces = double the audit cost).
