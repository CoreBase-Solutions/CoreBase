# ADR-0011 — Risk-based AI autonomy classes

- **Status:** Accepted (2026-09-17) — new for v1.0 (see ARCHITECTURE.md §15.2)
- **Date:** 2026-09-17
- **Supersedes:** none · **Superseded by:** none

## Context

AI capability levels (copilot → assistant → agent) require a formal autonomy model; otherwise every AI feature relitigates "what may it do by itself?" and excessive agency becomes the default. AI must never become a security bypass, and some operations must never be autonomously executed regardless of policy.

## Decision

Tools declare a **risk class** in the tool registration (ADR-0010); the AI runtime enforces the class mechanically:

| Class | Autonomy |
|---|---|
| **LOW** | Execute automatically; fully audited (drafts, categorization, read-only analysis) |
| **MEDIUM** | Execute inside explicit policies and thresholds (amount caps, state restrictions, rate limits) |
| **HIGH** | Prepare → **human approval** (platform approvals primitive, ADR-0012) → execution |
| **CRITICAL** | **Analyze/recommend only.** Execution only via an explicitly designed secure workflow with layered approval |

CRITICAL examples: payments, bank account changes, payroll, tax filing, ledger posting, destructive operations, permission/security changes, master-data changes, high-value purchases.

Classes are declared per tool by the owning module and reviewed at install/upgrade (consent flow, INV-13). The runtime rejects undeclared or misclassified tools. Misclassification discovered later is a security incident with a runbook (§23.4).

## Consequences

Autonomy is a reviewable, mechanical property — not per-feature judgment calls. Accepts: friction for legitimate HIGH-class automations (mitigated by well-designed approval policies), and the cost of class review at every install/upgrade.

## Alternatives considered

Per-feature autonomy decisions (rejected: inconsistent, unauditable). Purely policy-threshold-based autonomy without classes (rejected: thresholds alone don't capture "must never be autonomous" operations).
