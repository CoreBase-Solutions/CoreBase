# Phase 8 — Versioned Regulatory Rule Engine Specification V1
## Effective-Dated Parameters + Programmatic Boundaries + Deterministic Execution + Approval State Machine

**Document Identifier:** `COREBASE-SPEC-PHASE8-017`  
**Status:** PROPOSED — READY FOR INDEPENDENT REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Governing ADRs:** ADR-0008, ADR-0011, ADR-0013, ADR-0017, ADR-0018, ADR-0020, Proposed ADR-0026  
**Core Invariants Enforced:** INV-01, INV-02, INV-08, INV-09, INV-17, INV-18, INV-22  

---

## 1. Architectural Mission & Core Principles

The **CoreBase Versioned Regulatory Rule Engine** bridges the gap between approved legal intelligence and runtime enterprise accounting execution. Its responsibilities are:
1. To represent all statutory fiscal, tax, and accounting rules as **immutable, effective-dated, versioned data contracts**.
2. To strictly enforce the boundary between **parameterized rule updates** (distributable as signed data) and **programmatic logic changes** (requiring reviewed Python code releases).
3. To guarantee **historical reproducibility** and **ledger immutability**: queries for any historical accounting period resolve the exact statutory rules in force on that transaction date, without ever re-interpreting or altering posted financial entries.
4. To integrate seamlessly with existing platform contracts, specifically `corebase_localization_contracts` (ADR-0013).

---

## 2. Package Decomposition & Boundary Architecture

In strict compliance with CoreBase modular monolith principles (ADR-0004, ADR-0017), the regulatory update system is decomposed into five focused Python packages:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        COREBASE REGULATORY PACKAGE ECOSYSTEM                           │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│   1. corebase_regulatory_sources                                                      │
│      - Adapters: Adapter A (API), Adapter B (Permitted Web), Adapter C (Import).       │
│      - Rate limiters, fail-closed router, provenance hashing, health state machine.   │
│                                  │                                                     │
│                                  ▼                                                     │
│   2. corebase_regulatory_monitor                                                       │
│      - Scheduled polling jobs, canonical text normalizer, article AST parser.          │
│      - SHA-256 node diffing, legislative change categorization, change event emitter.  │
│                                  │                                                     │
│                                  ▼                                                     │
│   3. corebase_legal_intelligence                                                       │
│      - Local AI inference runner (Ollama / vLLM client: Qwen 2.5 14B/32B).             │
│      - Pydantic v2 12-element schema extractor, epistemic tagger, citation validator.  │
│      - Hallucination guardrails and proposal compilation.                              │
│                                  │                                                     │
│                                  ▼                                                     │
│   4. corebase_regulatory_rule_registry                                                │
│      - Versioned rule registry, effective-dating intervals, parameter validators.      │
│      - Maker-checker approval state machine, test fixture regression runner.           │
│                                  │                                                     │
│                                  ▼                                                     │
│   5. corebase_compliance_update_service                                                │
│      - Release packaging, Ed25519 cryptographic signing, release manifest generator.   │
│      - Tenant eligibility resolver, activation scheduler, emergency suspension.        │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Parameterized Updates vs. Programmatic Logic Updates

A dangerous architectural anti-pattern is falsely claiming that *every* legislative amendment can be implemented purely through runtime configuration. CoreBase explicitly classifies statutory updates into two distinct engineering categories:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                   REGULATORY UPDATE CLASSIFICATION MATRIX                              │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│  CATEGORY 1: PARAMETERIZED RULE UPDATES (DYNAMIC RELEASE)                              │
│  - Nature: Pure quantitative or tabular changes to existing calculation models.        │
│  - Distribution Mechanism: Distributed dynamically as signed Regulatory Update         │
│    Packages (.rup) without restarting backend application processes or redeploying code.│
│  - Examples in Azerbaijan:                                                             │
│    • Standard VAT rate change (e.g. 18% -> 20%).                                       │
│    • Personal Income Tax bracket thresholds & rates (e.g. Art. 101.1-1 2026 reform:     │
│      3% up to 2,500 AZN; 10% on 2,500–8,000 AZN; 14% on excess).                       │
│    • Mandatory Social Insurance (MDSS) contribution percentages (25% / 21% splits).    │
│    • Law on Cashless Settlements monthly limits (15,000 AZN -> 20,000 AZN).            │
│    • Statutory annual minimum wage or basic exemption deduction amounts (Art. 102).   │
│                                                                                        │
│  CATEGORY 2: PROGRAMMATIC LOGIC UPDATES (CODE RELEASE REQUIRED)                        │
│  - Nature: Structural additions to business workflows, database schemas, or protocols. │
│  - Distribution Mechanism: Implemented as Python code in the appropriate country pack  │
│    (e.g. corebase_accounting_az), subjected to full CI/CD, and deployed as a semantic  │
│    versioned release (e.g. v1.4.0) with database migrations.                           │
│  - Examples in Azerbaijan:                                                             │
│    • Introduction of a brand-new e-Qaimə document type (e.g. new EQ-10 type).          │
│    • Replacement of XML digital signature schemas with a new PKI algorithm.           │
│    • Introduction of a completely new tax regime requiring novel ledger balance models. │
│    • Statutory restructuring of the 9-class National Chart of Accounts (VHP).          │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Comprehensive Rule Metadata & Data Contracts

Every regulatory rule version maintained in `corebase_regulatory_rule_registry` adheres to strict Pydantic v2 schemas:

```python
"""corebase_regulatory_rule_registry.models — Strict Regulatory Rule Models."""

from datetime import date, datetime
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field
from corebase_localization_contracts.effective_dating import EffectiveInterval


class RuleApprovalStatus(str, Enum):
    DRAFT = "DRAFT"
    REGRESSION_TESTING = "REGRESSION_TESTING"
    PENDING_TAX_ATTORNEY_APPROVAL = "PENDING_TAX_ATTORNEY_APPROVAL"
    PENDING_CHIEF_ACCOUNTANT_APPROVAL = "PENDING_CHIEF_ACCOUNTANT_APPROVAL"
    APPROVED = "APPROVED"
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    REVOKED = "REVOKED"


class SpecialistApprovalRecord(BaseModel):
    """Cryptographic maker-checker approval evidence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    approver_user_id: str
    approver_role: Literal["LICENSED_TAX_ATTORNEY", "CERTIFIED_CHIEF_ACCOUNTANT"]
    approver_name: str
    license_registration_number: str
    approved_at: datetime
    digital_signature_hash: str = Field(
        description="HMAC/Ed25519 signature of the rule version payload"
    )


class RuleApplicabilityCriteria(BaseModel):
    """Company-level filtering predicates."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    jurisdiction: str = "AZ"
    enterprise_sizes: list[Literal["MICRO", "SMALL", "MEDIUM", "LARGE", "PIE", "ALL"]]
    tax_regimes: list[Literal["STANDARD_VAT_PROFIT", "SIMPLIFIED_TAX", "SPECIAL_ZONE", "ALL"]]
    sectors: list[Literal["NON_OIL_PRIVATE", "OIL_GAS_OR_STATE", "ALL"]]
    requires_vat_registration: bool | None = None


class VersionedRegulatoryRule(BaseModel):
    """Immutable, effective-dated regulatory rule record."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule_id: str = Field(min_length=3, max_length=64, description="E.g. az-tax-pit-2026-non-oil")
    version: int = Field(ge=1)
    rule_domain: Literal[
        "TAX_VAT", "TAX_PIT", "TAX_PROFIT", "PAYROLL_MDSS", "CASHLESS_LIMIT", "CHART_OF_ACCOUNTS"
    ]
    jurisdiction: str = "AZ"
    legal_authority: str = Field(description="E.g. Milli Məclis / AR Vergi Məcəlləsi")
    statutory_citations: list[str] = Field(
        min_length=1, description="E.g. ['Tax Code Art 101.1-1', 'Law No 123-VIQD']"
    )
    official_source_urls: list[str] = Field(min_length=1)

    interval: EffectiveInterval
    applicability: RuleApplicabilityCriteria

    # Deterministic calculation specification (JSON parameter dictionary)
    payload: dict[str, Any]

    # Audit & Verification Evidence
    approval_records: tuple[SpecialistApprovalRecord, ...]
    regression_test_run_id: str
    regression_fixtures_passed_count: int = Field(ge=100)
    status: RuleApprovalStatus
    rollback_rule_version: int | None = None
    created_at: datetime
```

---

## 5. Integration with `corebase_localization_contracts`

The Versioned Regulatory Rule Engine directly implements and feeds the platform localization contracts defined in ADR-0013:

```python
"""corebase_regulatory_rule_registry.adapters — Binding to ADR-0013 Localization Ports."""

from datetime import date
from corebase_localization_contracts import (
    CompanyBinding,
    EffectiveDatedRule,
    EffectiveInterval,
    PayrollTaxProvider,
    TaxRuleProvider,
    snapshot_from_rule,
)
from corebase_regulatory_rule_registry.models import VersionedRegulatoryRule


class LocalizedTaxRuleProvider(TaxRuleProvider):
    """Implements ADR-0013 TaxRuleProvider backed by the Versioned Rule Registry."""

    def __init__(self, rule_repository: "RuleRepository"):
        self._repo = rule_repository

    def tax_rules(self, company: CompanyBinding, at: EffectiveInterval) -> list[EffectiveDatedRule]:
        # Resolves active approved rules for company's jurisdiction and attributes
        rules: list[VersionedRegulatoryRule] = self._repo.find_effective_rules(
            jurisdiction=company.primary_country_pack, domain="TAX_VAT", at_date=at.valid_from
        )
        return [
            EffectiveDatedRule(
                rule_id=r.rule_id, version=r.version, interval=r.interval, payload=r.payload
            )
            for r in rules
        ]
```

### Document Rule Snapshotting (Invariant INV-22)
When an invoice, payroll slip, or journal entry is posted, CoreBase executes `snapshot_from_rule(rule, country_pack)` and embeds the resulting `RuleSnapshot` directly into the immutable document JSON. If a tax rate changes in 2027, an audit of a 2026 invoice reads the embedded 2026 snapshot—guaranteeing 100% deterministic audit reproducibility.

---

## 6. Financial Ledger Immutability & Reversal Protocol

Under Architectural Invariant INV-18:
> **Financial ledgers are strictly append-only. UPDATE and DELETE privileges are permanently revoked from the application database role on all posted accounting tables.**

A regulatory rule update:
1. **Never rewrites historical general ledger entries:** If an amendment enacted in March 2026 retroactively applies to January 1, 2026, CoreBase does NOT run `UPDATE accounting_entries SET amount = ...`.
2. **Deterministic Prior-Period Adjustment Protocol:**
   - The system identifies all transactions posted between the retroactive effective date and the publication date.
   - It calculates the variance between the historical calculation and the newly approved retroactive rule.
   - It drafts formal **compensating reversing entries** (*Düzəliş / Əks-provodka*) dated on the current open fiscal period, referencing the original entries and the retroactive rule package ID.
   - The adjustment entries must pass standard Maker-Checker review before posting.

---

## 7. Approval State Machine

A regulatory rule cannot be activated without traversing a strict multi-stage state machine:

```
[DRAFT: Compiled from Local AI Proposal]
                    │
                    ▼
[REGRESSION_TESTING: Automated Execution of 10,000+ Test Fixtures]
                    │ (Passes 100% with zero discrepancies)
                    ▼
[PENDING_TAX_ATTORNEY_APPROVAL: Statutory Citation & Bracket Verification]
                    │ (Cryptographic Sign-off by Licensed Tax Attorney)
                    ▼
[PENDING_CHIEF_ACCOUNTANT_APPROVAL: Accounting Debit/Credit & Formula Sign-off]
                    │ (Cryptographic Sign-off by Certified Chief Accountant)
                    ▼
[APPROVED: Compiled into Signed Regulatory Update Package (.rup)]
                    │
                    ▼
[ACTIVE: Statutory valid_from date reached; serving runtime calculations]
                    │
                    ├─── (Superseded by newer statutory version) ───► [SUPERSEDED]
                    │
                    └─── (Emergency flaw detected / Kill-Switch) ───► [REVOKED]
```

---

## 8. Relational Persistence Schema (PostgreSQL)

```sql
-- PostgreSQL 16+ Schema for Versioned Rule Registry
CREATE TABLE corebase_regulatory.rule_definitions (
    id VARCHAR(64) NOT NULL,
    version INTEGER NOT NULL,
    rule_domain VARCHAR(32) NOT NULL,
    jurisdiction VARCHAR(2) NOT NULL DEFAULT 'AZ',
    legal_authority TEXT NOT NULL,
    statutory_citations TEXT[] NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE,
    applicability_criteria JSONB NOT NULL,
    payload JSONB NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
    regression_test_run_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id, version)
);

CREATE TABLE corebase_regulatory.rule_approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_id VARCHAR(64) NOT NULL,
    rule_version INTEGER NOT NULL,
    approver_user_id VARCHAR(64) NOT NULL,
    approver_role VARCHAR(64) NOT NULL,
    approver_name TEXT NOT NULL,
    license_registration_number TEXT NOT NULL,
    digital_signature_hash TEXT NOT NULL,
    approved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (rule_id, rule_version) REFERENCES corebase_regulatory.rule_definitions(id, version)
);

CREATE INDEX idx_rules_lookup ON corebase_regulatory.rule_definitions(rule_domain, jurisdiction, valid_from, valid_to);
```
