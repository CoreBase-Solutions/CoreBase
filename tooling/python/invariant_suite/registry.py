"""Invariant registry — INV-01..INV-22 (ADR-0015, ARCHITECTURE.md §3).

Every invariant is classified exactly one of:
- ENFORCED: an executable proof runs in this suite (fails CI on violation);
- STRUCTURALLY_SCAFFOLDED: the Phase 0 contract/structural seam exists and is
  tested at scaffolding level; full enforcement lands with its phase;
- DEFERRED_BY_ARCHITECTURE: the invariant's enforcement point is a later
  phase by the approved roadmap (§30); nothing in Phase 0 can violate it
  because the machinery does not exist yet.

Definitions are transcribed from ARCHITECTURE.md §3 — never invented.
PASS requires executable or structurally verifiable evidence (charter §37).
"""

from dataclasses import dataclass
from enum import StrEnum

ENFORCED = "ENFORCED"
STRUCTURALLY_SCAFFOLDED = "STRUCTURALLY_SCAFFOLDED"
DEFERRED_BY_ARCHITECTURE = "DEFERRED_BY_ARCHITECTURE"

Classification = StrEnum(
    "Classification",
    {
        "ENFORCED": ENFORCED,
        "STRUCTURALLY_SCAFFOLDED": STRUCTURALLY_SCAFFOLDED,
        "DEFERRED_BY_ARCHITECTURE": DEFERRED_BY_ARCHITECTURE,
    },
)


@dataclass(frozen=True)
class Invariant:
    id: str
    summary: str
    classification: str
    proof: str  # how this suite proves it in Phase 0


REGISTRY: tuple[Invariant, ...] = (
    Invariant(
        "INV-01",
        "Platform Core contains no industry-specific logic.",
        ENFORCED,
        "boundary_check.scan_tree: core packages import no pack namespaces; tier-direction "
        "machinery in corebase_manifest rejects core→module dependencies.",
    ),
    Invariant(
        "INV-02",
        "No country-specific fiscal logic in core (no country names/rates/gov endpoints).",
        ENFORCED,
        "boundary_check COUNTRY_MARKERS literal scan over core packages.",
    ),
    Invariant(
        "INV-03",
        "Tenant isolation never depends solely on app code (RLS, fail-closed).",
        ENFORCED,
        "Real-PostgreSQL attack suite (pg_test_harness/tests/test_rls_isolation.py): "
        "FORCED RLS verified in pg_class, cross-tenant SELECT/UPDATE/DELETE/INSERT "
        "fail, missing/invalid/forged context fails closed, runtime role holds no "
        "BYPASSRLS and cannot disable RLS. Promotion requires that suite to pass; "
        "the suite skips (openly) only where the postgresql-binaries wheel is absent.",
    ),
    Invariant(
        "INV-04",
        "No cross-module private-table access / cross-schema coupling.",
        ENFORCED,
        "boundary_check: core packages use top-level sibling imports only — deep imports "
        "into sibling internals and core→seam imports are banned; manifest tier-violation "
        "machinery (ADR-0007) is executable. Database schema isolation itself lands with "
        "Phase 1 schemas.",
    ),
    Invariant(
        "INV-05",
        "AI cannot bypass PolicyService; AI is an actor, never an administrator.",
        ENFORCED,
        "corebase_ai_contracts: tool invocation requires authorization_decision; tools "
        "require permissions; AiPrincipal binds tenant + human intent.",
    ),
    Invariant(
        "INV-06",
        "Automation cannot bypass PolicyService; least-privilege re-checked authority.",
        STRUCTURALLY_SCAFFOLDED,
        "AutomationExecutionActor has declared authority + tenant scope (no 'user' type); "
        "workflow steps carry idempotency keys. Policy re-check is a Phase 1+ host duty.",
    ),
    Invariant(
        "INV-07",
        "Country integrations implemented only from verified official documentation.",
        DEFERRED_BY_ARCHITECTURE,
        "Pack review gate + SOURCES.md apply from the first country pack (Phase 6+).",
    ),
    Invariant(
        "INV-08",
        "Critical business state changes are auditable (platform interceptor).",
        ENFORCED,
        "AuditService choke point (corebase_core.audit) with DB-level append-only "
        "guarantees (grants + BEFORE trigger, migration 0001); tamper-evidence proven "
        "on real PostgreSQL (test_audit_log_is_append_only_for_runtime_role) and hash-chain "
        "re-verification after gate 2/3 flows (test_module_lifecycle, test_approvals_api); "
        "chain primitives property-tested in corebase_core/tests/test_audit_chain.py.",
    ),
    Invariant(
        "INV-09",
        "Money never uses floating-point arithmetic.",
        ENFORCED,
        "corebase_contracts.money: integer minor units, float/bool rejected at boundary, "
        "property tests; persistence mapping is NUMERIC(20,6) from Phase 1.",
    ),
    Invariant(
        "INV-10",
        "Zero Re-Entry: existing business data is not manually re-entered.",
        DEFERRED_BY_ARCHITECTURE,
        "Golden-flow E2E per module chain (Phase 2+ when chains exist).",
    ),
    Invariant(
        "INV-11",
        "External systems only through explicit adapters/contracts.",
        ENFORCED,
        "boundary_check: network client imports banned in core; corebase_integration_"
        "contracts define the connector/webhook seam.",
    ),
    Invariant(
        "INV-12",
        "High-risk AI actions require policy+approval; CRITICAL is analysis-only.",
        ENFORCED,
        "can_execute_autonomously(HIGH/CRITICAL)=False; CRITICAL tools must be read-only; "
        "assert_legal_autonomy rejects illegal claims.",
    ),
    Invariant(
        "INV-13",
        "Extensions cannot silently escalate permissions (consent on diff).",
        STRUCTURALLY_SCAFFOLDED,
        "Manifests declare namespaced permissions (PERMISSION_KEY_MISMATCH check); the "
        "consent flow itself is Phase 1 (ADR-0007/INV-13).",
    ),
    Invariant(
        "INV-14",
        "Every tenant-owned data path carries tenant context end-to-end.",
        ENFORCED,
        "TenantContext/EventEnvelope/AiPrincipal/AutomationExecutionActor all fail "
        "closed without tenant_id (contract-level proof).",
    ),
    Invariant(
        "INV-15",
        "UI visibility is not authorization; server-side re-authorization.",
        DEFERRED_BY_ARCHITECTURE,
        "No endpoints/UI exist in Phase 0; API authz matrix tests arrive with Phase 1 API.",
    ),
    Invariant(
        "INV-16",
        "Dynamic customization (Studio) cannot weaken security invariants.",
        DEFERRED_BY_ARCHITECTURE,
        "Studio is a later phase (§10); seams kept clean per §33.",
    ),
    Invariant(
        "INV-17",
        "Deterministic business truth computed by deterministic versioned rules.",
        DEFERRED_BY_ARCHITECTURE,
        "Posting engines arrive Phase 7; AI outputs enter only as drafts (contracts "
        "already encode draft-produced outcome).",
    ),
    Invariant(
        "INV-18",
        "Financial/stock ledgers are append-only; corrections are reversing entries.",
        DEFERRED_BY_ARCHITECTURE,
        "Ledger tables/roles arrive Phase 7 (§30).",
    ),
    Invariant(
        "INV-19",
        "Event/automation processing is at-least-once and idempotent.",
        ENFORCED,
        "DeliverySemantics fixture (envelope.id idempotency); workflow steps require "
        "idempotency_key; execution actors carry execution_id/correlation_id.",
    ),
    Invariant(
        "INV-20",
        "No dynamic loading of untrusted runtime code — ever.",
        ENFORCED,
        "boundary_check: importlib/import_module/eval/exec/compile banned in core.",
    ),
    Invariant(
        "INV-21",
        "Authorization and audit each have exactly one choke point.",
        STRUCTURALLY_SCAFFOLDED,
        "Phase 0 has zero authorization implementations (correct state); capability "
        "registry exposes no can()/check() — discovery is not authorization.",
    ),
    Invariant(
        "INV-22",
        "Fiscal rules effective-dated and versioned; history never re-interpreted.",
        ENFORCED,
        "EffectiveInterval/resolve_rule fail-closed resolution; frozen RuleSnapshot for documents.",
    ),
)


def by_id(inv_id: str) -> Invariant:
    for inv in REGISTRY:
        if inv.id == inv_id:
            return inv
    raise KeyError(f"unknown invariant: {inv_id}")


def all_enforced() -> tuple[Invariant, ...]:
    return tuple(i for i in REGISTRY if i.classification == ENFORCED)


__all__ = [
    "DEFERRED_BY_ARCHITECTURE",
    "ENFORCED",
    "REGISTRY",
    "STRUCTURALLY_SCAFFOLDED",
    "Classification",
    "Invariant",
    "all_enforced",
    "by_id",
]
