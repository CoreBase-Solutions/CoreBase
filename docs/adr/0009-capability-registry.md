# ADR-0009 — Capability registry as the discovery mechanism

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §8.5)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

AI, automation, the integration platform, the UI shell, and Studio all need to know what a tenant's installed modules expose. Hardcoding module knowledge into any consumer (especially AI) does not scale and breaks the Unknown Industry Test: a future, unanticipated module must be AI-usable, automation-targetable, and UI-visible **without changing the AI platform, the automation engine, or the shell**.

## Decision

Every module's manifest contributions compile into a **capability registry** — a machine-readable, per-tenant catalog of installed capabilities:

- entities (with read/write contracts), services, events (versioned schemas), permissions, **AI tools (with risk classes)**, automation triggers, UI workspaces/navigation, localization providers, read models.
- Registry entries are versioned; consumers validate against the platform contract version at load.
- Consumers — AI (context + tools), automation (rule targets), integration (webhook subscriptions), UI shell (navigation/workspaces), Studio (relation targets) — read **only** from the registry, never from module internals.

## Consequences

A new module becomes visible to all five consumers on install, with zero platform changes. Accepts: registry staleness must be managed (registry rebuilds on install/enable/disable, tested), and manifest quality becomes load-bearing (validated at build and install time).

## Alternatives considered

Hardcoded knowledge per consumer (rejected: every new module changes every consumer — the exact failure mode the vision prohibits). Runtime reflection over module code (rejected: blurs public/internal boundaries and weakens the security review surface).
