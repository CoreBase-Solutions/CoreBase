# ADR-0013 — Localization framework before country packs

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §11)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

v0.1 already defined country packs behind localization ports, but its roadmap shipped the AZ pack (Phase 9) before the framework's rules were formalized — risking AZ-specific assumptions leaking into ports and making country 2 a core-change event. The vision requires localization for potentially any country, resolved per legal company (ADR-0008), with government integrations never invented (INV-07).

## Decision

1. The **framework exists before the first pack**: localization ports (`TaxRuleProvider`, `ChartOfAccountsTemplate`, `FiscalCalendarProvider`, `EDocumentProvider`, `GovReportingProvider`, `DigitalSignatureProvider`, `BankingProvider`, `PaymentProvider`, `PayrollTaxProvider`, `IdentityFormatProvider`, `AddressFormatProvider`, `LegalDocumentProvider`, `ComplianceRuleProvider`) — all optional per country — plus effective-dated rule resolution, document rule-snapshotting, and a **pack test harness**.
2. The AZ pack is the framework's first **consumer** and validation case, not its co-designer: any AZ-specific need that cannot be expressed through the ports is a framework gap to fix via ADR, not a reason to special-case AZ.
3. **Acceptance test**: adding country pack N+1 requires zero Platform Core changes and zero changes to pack N. Proven first with a fixture pack (§27), then with the second real country.
4. **Compliance gate** (INV-07): a pack's government integrations are implemented only from verified official documentation and authorized interfaces, cited in the pack's `SOURCES.md`, reviewed, and feature-flagged before rollout.

## Consequences

Country 2+ becomes config-and-content work rather than engineering; fiscal history is stable under rule changes (INV-22). Accepts: the ports must be designed for generality up front (effective-dating, snapshots), which adds Phase 0/6 design effort.

## Alternatives considered

Pack-first (ship AZ, generalize later) — rejected: historically produces exactly the core forks and hardcoded tax logic this framework exists to prevent.
