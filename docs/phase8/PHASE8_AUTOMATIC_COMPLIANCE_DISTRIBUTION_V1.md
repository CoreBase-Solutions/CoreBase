# Phase 8 — Automatic Compliance Update Distribution Specification V1
## Centralized Packaging + Ed25519 Cryptographic Signatures + Tenant Eligibility Resolution + Offline Synchronization

**Document Identifier:** `COREBASE-SPEC-PHASE8-018`  
**Status:** PROPOSED — READY FOR INDEPENDENT REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Governing ADRs:** ADR-0003, ADR-0008, ADR-0013, ADR-0017, ADR-0018, ADR-0020, Proposed ADR-0026  
**Core Invariants Enforced:** INV-03, INV-08, INV-13, INV-14, INV-20, INV-22  

---

## 1. Architectural Mission & Core Principles

The **CoreBase Compliance Update Service** is responsible for distributing approved, versioned regulatory rule updates from the central compliance engineering authority to eligible CoreBase customer environments.

### 1.1 Non-Negotiable Operational Principles
1. **Analyze Once, Distribute Everywhere:** Legal interpretation is executed **once** at the CoreBase Compliance Authority hub using local AI, verified by licensed human specialists, and distributed as a signed package. Customer production environments **never** execute local or cloud LLMs to discover or generate compliance rules.
2. **Cryptographic Release Verification (Invariant INV-20):** Every regulatory update package is signed with the **CoreBase Compliance Root Key** using **Ed25519** digital signatures. Customer instances verify the signature and SHA-256 payload digests locally before installing or activating any rule.
3. **Discriminatory Company Eligibility (ADR-0008):** Regulatory rules are never applied globally without regard to company attributes. The engine evaluates legal jurisdiction, enterprise size (Micro vs Large), sector (Non-oil private vs Oil/gas/state), and tax regime (VAT vs Simplified) before activating rules for a specific legal entity.
4. **Offline & Air-Gapped Operational Sovereignty:** Customer environments operating in air-gapped sovereign networks or experiencing temporary internet outages can ingest signed updates via offline file import, verifying authenticity without external network calls.
5. **Emergency Suspension Kill-Switch:** An authorized compliance administrator can instantly suspend or roll back a disputed regulatory rule globally or per tenant through an emergency revocation package.

---

## 2. Regulatory Update Package (.rup) Specification

A **Regulatory Update Package** is an immutable, standardized, cryptographically sealed release artifact structured as a compressed ZIP or JSON container:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                   REGULATORY UPDATE PACKAGE (.rup) STRUCTURE                           │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│  ├── manifest.json                  # Metadata, version bounds, dependency graph       │
│  ├── rules/                         # Versioned regulatory rule definitions (JSON)     │
│  │   ├── az_tax_vat_2026.json                                                          │
│  │   └── az_tax_pit_101_1_1.json                                                       │
│  ├── test_vectors/                  # Specialist-verified accounting fixtures          │
│  │   ├── test_vat_fixtures.json                                                        │
│  │   └── test_payroll_fixtures.json                                                    │
│  ├── approvals.json                 # Sign-off records: Tax Attorney & Chief Accountant │
│  └── signature.sig                  # Ed25519 detached digital signature over manifest │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.1 Pydantic v2 Release Manifest Contract
```python
"""corebase_compliance_update_service.manifest — Release Manifest Contracts."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class RuleDependency(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    rule_id: str
    minimum_version: int


class RegulatoryPackageManifest(BaseModel):
    """The authoritative release manifest of a Regulatory Update Package."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    package_id: str = Field(description="Unique package slug (e.g. rup-az-2026-pit-reform-v1)")
    format_version: Literal["1.0"] = "1.0"
    jurisdiction: str = "AZ"
    release_sequence_number: int = Field(ge=1)
    issued_at: datetime

    # Platform & Country Pack Compatibility Bounds
    minimum_corebase_version: str = Field(description="E.g. >= 1.0.0")
    required_country_packs: list[str] = Field(description="E.g. ['corebase_accounting_az>=1.0.0']")
    dependencies: list[RuleDependency] = Field(default_factory=list)

    # Cryptographic Verification
    payload_sha256: str = Field(
        min_length=64, max_length=64, description="SHA-256 of all rule files combined"
    )
    signing_key_fingerprint: str = Field(
        min_length=16, description="Identifier of the CoreBase Authority Key"
    )

    # Release Notes & Specialist Summary
    legal_summary_az: str
    legal_summary_en: str
    is_emergency_hotfix: bool = False
```

---

## 3. Cryptographic Verification & Signing Protocol

To prevent supply-chain attacks, tampering, or malicious rule injection (Invariant INV-20), CoreBase enforces a strict asymmetric cryptography pipeline using **Ed25519 (RFC 8032)**:

```
[CoreBase Compliance Authority (Secure Build Air-Gap)]
          │
          │ 1. Compile rules, fixtures, and approvals into package container
          │ 2. Compute canonical SHA-256 hash of manifest.json
          │ 3. Sign hash with Ed25519 Compliance Private Key (stored in HSM)
          ▼
[Signed .rup Package] ─── (HTTPS Transport / S3 / Air-Gapped USB) ───► [Customer CoreBase Instance]
                                                                                │
                                                                                ▼
[Local Cryptographic Ingestion Gate]
1. Load CoreBase Compliance Public Key (pinned in local trust store: /etc/corebase/pki)
2. Verify Ed25519 signature over manifest.json
3. Compute SHA-256 digest of extracted rule files; compare with payload_sha256 in manifest
4. IF signature invalid OR hash mismatch:
   -> HARD REJECTION: Package discarded; security incident logged (INV-20).
5. IF verification succeeds:
   -> Execute internal test vectors against local rule engine.
   -> IF test vectors pass: Stage rules in PENDING_ACTIVATION state.
```

---

## 4. Tenant & Legal Company Eligibility Resolution

In multi-tenant or multi-company deployments, an update that applies to a private non-oil firm must **never** be applied to a state-owned oil enterprise. The eligibility resolver evaluates legal company attributes:

```python
"""corebase_compliance_update_service.eligibility — Tenant Eligibility Engine."""

from dataclasses import dataclass
from corebase_regulatory_rule_registry.models import RuleApplicabilityCriteria


@dataclass(frozen=True)
class CompanyComplianceProfile:
    """Legal company operational profile (ADR-0008 company context)."""

    company_id: str
    tenant_id: str
    country_code: str  # E.g. 'AZ'
    enterprise_size: str  # 'MICRO', 'SMALL', 'MEDIUM', 'LARGE', 'PIE'
    is_vat_registered: bool
    tax_regime: str  # 'STANDARD_VAT_PROFIT', 'SIMPLIFIED_TAX'
    is_oil_or_state_sector: bool  # Critical for Tax Code Art. 101.1-1


class EligibilityResolver:
    """Evaluates whether a rule version applies to a specific legal company."""

    @staticmethod
    def is_eligible(criteria: RuleApplicabilityCriteria, profile: CompanyComplianceProfile) -> bool:
        # Jurisdiction check
        if criteria.jurisdiction != profile.country_code:
            return False

        # Enterprise size check
        if "ALL" not in criteria.enterprise_sizes:
            if profile.enterprise_size not in criteria.enterprise_sizes:
                return False

        # Tax regime check
        if "ALL" not in criteria.tax_regimes:
            if profile.tax_regime not in criteria.tax_regimes:
                return False

        # Sector check (Tax Code 101.1-1 non-oil/gas private vs oil/gas/state)
        if "ALL" not in criteria.sectors:
            company_sector = (
                "OIL_GAS_OR_STATE" if profile.is_oil_or_state_sector else "NON_OIL_PRIVATE"
            )
            if company_sector not in criteria.sectors:
                return False

        # VAT registration check
        if criteria.requires_vat_registration is not None:
            if criteria.requires_vat_registration != profile.is_vat_registered:
                return False

        return True
```

---

## 5. Deployment Topologies & Synchronization Workflows

CoreBase accommodates three distinct deployment topologies:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        DEPLOYMENT TOPOLOGY SYNCHRONIZATION                             │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│  TOPOLOGY 1: MULTI-TENANT CLOUD SAAS                                                   │
│  - CoreBase central operations hub ingests and signs the .rup package.                 │
│  - Dispatches package via internal event bus (corebase.compliance.package.released).   │
│  - Worker evaluates eligibility across all tenants and registers tenant activations.   │
│  - Scheduled worker cleanly switches rule to ACTIVE at 00:00:00 on valid_from date.    │
│                                                                                        │
│  TOPOLOGY 2: CUSTOMER-MANAGED / ON-PREMISES CONNECTED                                  │
│  - Scheduled background worker polls https://updates.corebase.solutions/v1/packages.  │
│  - Checks local installed sequence against central release sequence.                   │
│  - Downloads delta package over TLS with mutual verification.                          │
│  - Verifies Ed25519 signature locally; stages and activates rules automatically.       │
│                                                                                        │
│  TOPOLOGY 3: AIR-GAPPED / SOVEREIGN OFFLINE DEPLOYMENTS                                │
│  - Customer compliance officer downloads signed .rup package from authorized portal.   │
│  - Imports package via CoreBase Administrator UI: Settings -> Regulatory Updates.      │
│  - System verifies Ed25519 signature using offline trusted root certificate.           │
│  - Executes automated test vectors locally; activates on valid_from date.              │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 6. Emergency Suspension & Safe Rollback (Kill-Switch)

If a defect or legal error is discovered in an active regulatory rule post-distribution:
1. **Emergency Revocation Package:** The central authority issues an emergency revocation package containing a signed **Rule Revocation Notice**.
2. **Immediate Runtime Suspension:** Upon ingesting the revocation notice, the local rule engine marks the target rule as `REVOKED`.
3. **Deterministic Fallback:**
   - If a designated `rollback_rule_version` exists, the engine automatically restores the previous valid version.
   - If no previous version exists, the system flags the regulatory domain as `MANUAL_OVERRIDE_REQUIRED`, notifies the tenant Chief Financial Officer, and blocks automated invoice/payroll posting until manual parameters are configured.
4. **Audit Trail Preservation:** The revocation event is immutably recorded in `corebase_regulatory.rule_activations`. Past posted documents retaining snapshots of the revoked rule are flagged for compliance review.

---

## 7. Relational Persistence Schema (PostgreSQL)

```sql
-- PostgreSQL 16+ Schema for Compliance Distribution & Tenant Activations
CREATE TABLE corebase_regulatory.update_packages (
    id VARCHAR(128) PRIMARY KEY,
    release_sequence INTEGER NOT NULL UNIQUE,
    jurisdiction VARCHAR(2) NOT NULL DEFAULT 'AZ',
    issued_at TIMESTAMPTZ NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    signature_bytes BYTEA NOT NULL,
    signing_key_id VARCHAR(64) NOT NULL,
    manifest JSONB NOT NULL,
    is_revoked BOOLEAN NOT NULL DEFAULT FALSE,
    installed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Tenant-scoped rule activations (RLS forced per ADR-0003 / ADR-0020)
CREATE TABLE corebase_regulatory.tenant_rule_activations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    company_id UUID NOT NULL,
    rule_id VARCHAR(64) NOT NULL,
    rule_version INTEGER NOT NULL,
    package_id VARCHAR(128) NOT NULL REFERENCES corebase_regulatory.update_packages(id),
    status VARCHAR(32) NOT NULL DEFAULT 'PENDING_ACTIVATION', -- PENDING_ACTIVATION, ACTIVE, REVOKED
    effective_from DATE NOT NULL,
    effective_to DATE,
    activated_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, company_id, rule_id, rule_version)
);

-- Forced RLS Policy for Tenant Security (INV-03)
ALTER TABLE corebase_regulatory.tenant_rule_activations ENABLE ROW LEVEL SECURITY;
ALTER TABLE corebase_regulatory.tenant_rule_activations FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_rule_activations_isolation ON corebase_regulatory.tenant_rule_activations
    FOR ALL
    TO corebase_app
    USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid);
```
