# Phase 8 — Regulatory Intelligence Implementation Roadmap & Staged Delivery Plan V1
## Phased Delivery (Stages R1 to R6) + Prerequisites + Staffing + Release Gates + Migration Strategy

**Document Identifier:** `COREBASE-SPEC-PHASE8-021`  
**Status:** PROPOSED — DELIVERY & DEPENDENCY BLUEPRINT  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Governing ADRs:** ADR-0017, ADR-0019, ADR-0022, Proposed ADR-0026  
**Estimated Total Execution Duration:** 16 Weeks (Phased across 6 Release Gates)  

---

## 1. Executive Implementation Strategy

Building an enterprise-grade Regulatory Intelligence and Automatic Compliance Update System touches statutory law, distributed systems, cryptographic security, local AI engineering, and financial ledgers. Attempting a monolithic "big-bang" release would violate CoreBase engineering discipline and introduce unacceptable operational risk.

Therefore, the regulatory intelligence roadmap is decomposed into **six sequential, dependency-ordered implementation stages (Stages R1 through R6)**:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                 REGULATORY INTELLIGENCE STAGED DELIVERY GRAPH               │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   [Stage R1: Regulatory Source Foundation & Adapters]                       │
│   - Source registry, Adapter A (API), Adapter B (Web), Adapter C (Import)   │
│                                  │                                          │
│                                  ▼                                          │
│   [Stage R2: Regulatory Monitoring & Change Detection Engine]               │
│   - Canonical normalizer, AST parser, SHA-256 node diffing, health watcher  │
│                                  │                                          │
│                                  ▼                                          │
│   [Stage R3: Local AI Legal Intelligence & Guardrails]                      │
│   - Local Ollama/vLLM runner, Qwen 2.5, 12-element schema, epistemic tagger │
│                                  │                                          │
│                                  ▼                                          │
│   [Stage R4: Versioned Regulatory Rule Registry & Regression Harness]       │
│   - Effective-dated models, maker-checker approvals, Hypothesis test suite  │
│                                  │                                          │
│                                  ▼                                          │
│   [Stage R5: Automatic Cryptographic Distribution Service]                  │
│   - Ed25519 packaging, tenant eligibility, scheduled activation, kill-switch│
│                                  │                                          │
│                                  ▼                                          │
│   [Stage R6: Full Accounting & ERP Module Integration]                      │
│   - Bindings to General Ledger, Tax, Payroll, e-Qaimə, and Statutory Close  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Stage Breakdown & Definition of Done

### Stage R1 — Regulatory Source Foundation & Hybrid Adapters (Weeks 1–3)
- **Primary Package:** `corebase_regulatory_sources`
- **Scope:**
  - Database schema for `corebase_regulatory.sources` and `document_fetches`.
  - Implementation of Adapter A (Official API): CBAR FX daily XML feed integration.
  - Implementation of Adapter B (Permitted Public Web): Polite crawler respecting robots.txt, rate limiters, conditional HTTP caching (`If-Modified-Since`), and User-Agent identification.
  - Implementation of Adapter C (Official Document Import): Multipart file upload for PDF, XML, and HTML with ClamAV virus scanning and SHA-256 provenance capture.
  - `RegulatorySourceRouter` with fail-closed circuit breaker.
- **Dependencies:** PostgreSQL 16+ migrations, HashiCorp Vault `CredentialRef` integration (ADR-0018).
- **Exit Criteria / DoD:**
  - Automated tests prove Adapter B halts immediately upon receiving HTTP 403/429.
  - CBAR FX feed fetches and parses daily rates with zero data loss.
  - ClamAV scan successfully rejects EICAR test virus on manual upload.

---

### Stage R2 — Regulatory Monitoring & Change Detection Engine (Weeks 4–6)
- **Primary Package:** `corebase_regulatory_monitor`
- **Scope:**
  - Anti-layout-noise canonical text normalizer (Trafilatura + BeautifulSoup4 DOM extraction).
  - Azerbaijani legislative structure parser generating hierarchical AST: Part -> Chapter -> Article -> Paragraph -> Item.
  - Node-level SHA-256 cryptographic hashing.
  - Semantic diffing engine categorizing statutory modifications (new act, amendment, repeal, date change, rate change, threshold change).
  - Outage and health state machine (`COMPLIANT_ACTIVE`, `DEGRADED`, `BLOCKED`).
- **Dependencies:** Stage R1.
- **Exit Criteria / DoD:**
  - 50 synthetic HTML redesigns of unchanged legal text yield 0 false-positive change events.
  - Modifying 1 digit in a statutory tax bracket in test texts is detected with 100% reliability.
  - Unresponsive source transitions to `DEGRADED` within 24 hours.

---

### Stage R3 — Local AI Legal Intelligence & Guardrails (Weeks 7–9)
- **Primary Package:** `corebase_legal_intelligence`
- **Scope:**
  - Local inference runner connecting to Ollama / vLLM hosting Qwen 2.5 14B / 32B Instruct.
  - System prompt engineering enforcing temperature `0.0` and zero conversational preamble.
  - Pydantic v2 strict extraction for the 12-element `LegalImpactAnalysisResult`.
  - Epistemic certainty classifier (`DIRECT_STATUTORY` vs `AI_INTERPRETATION` vs `UNVERIFIED_ASSUMPTION`).
  - AST citation grounding verifier rejecting hallucinated statutory articles.
- **Dependencies:** Stage R2, local GPU hardware provisioning (min 16–24 GB VRAM).
- **Exit Criteria / DoD:**
  - Local model extracts 2026 PIT Reform (Art. 101.1-1) with 100% accuracy on brackets and dates.
  - Synthetic hallucinated article test triggers automatic hard rejection.
  - Zero outbound commercial cloud AI API calls during the entire test suite.

---

### Stage R4 — Versioned Rule Registry & Regression Harness (Weeks 10–12)
- **Primary Package:** `corebase_regulatory_rule_registry`
- **Scope:**
  - Effective-dated rule models (`VersionedRegulatoryRule`) with `EffectiveInterval[valid_from, valid_to)`.
  - Integration with `corebase_localization_contracts` (`TaxRuleProvider`, `PayrollTaxProvider`, `RuleSnapshot`).
  - Two-tier approval state machine requiring cryptographic sign-off from licensed Tax Attorney and Certified Chief Accountant.
  - Hypothesis property-based regression test suite running 10,000+ fixtures per rule package.
  - Prior-period retroactive adjustment protocol (compensating entries, INV-18).
- **Dependencies:** Stage R3.
- **Exit Criteria / DoD:**
  - 10,000 Hypothesis property runs prove zero balance errors and monotonic tax progression.
  - Unapproved rules are structurally rejected from runtime resolution.
  - Historical query resolves exact historical rule version without re-evaluating new rules (INV-22).

---

### Stage R5 — Automatic Cryptographic Distribution Service (Weeks 13–14)
- **Primary Package:** `corebase_compliance_update_service`
- **Scope:**
  - Regulatory Update Package (`.rup`) packaging and compression engine.
  - Ed25519 digital signature signing and local verification engine.
  - Tenant and company eligibility resolver (discriminating by size, VAT status, and sector).
  - Scheduled activation worker transitioning rules from `PENDING_ACTIVATION` to `ACTIVE` on `valid_from`.
  - Emergency suspension kill-switch and rollback mechanism.
  - Air-gapped manual package upload UI and offline verification.
- **Dependencies:** Stage R4.
- **Exit Criteria / DoD:**
  - Tampering with 1 byte of a `.rup` package causes immediate cryptographic rejection.
  - Rule targeted at non-oil private sector is proved to never activate for oil/gas state company.
  - Emergency Revocation Notice successfully deactivates active rule within 5 seconds.

---

### Stage R6 — Full Accounting & ERP Module Integration (Weeks 15–16)
- **Target Integration Domains:** `corebase_accounting`, `corebase_accounting_az`, `corebase_tax_az`, `corebase_payroll_az`, `corebase_einvoice_az`, `corebase_sales`, `corebase_purchase`.
- **Scope:**
  - Dynamic resolution of updated VAT rates in customer invoice creation (`corebase_sales`).
  - Dynamic resolution of 2026 progressive PIT tiers in monthly payroll journal generation (`corebase_payroll_az`).
  - Cashless Law monthly ceiling hard stops in payment disbursement (`corebase_accounting_az`).
  - End-to-end integration proof: Regulatory Source Change -> Local AI Analysis -> Specialist Approval -> Signed Package -> Automatic Tenant Activation -> Compliant Ledger Posting.
- **Dependencies:** Stage R5, existing Phase 8 Accounting packages.
- **Exit Criteria / DoD:**
  - End-to-end golden flow executes flawlessly across all modules without data re-entry (INV-10).
  - Posted general ledger lines remain 100% immutable throughout rule updates (INV-18).
  - All 22 Architectural Invariants validated and signed off by Principal Architect.

---

## 3. Resource Allocation & Team Staffing

Executing this roadmap requires the following dedicated multidisciplinary team:
- **1x Principal ERP Architect / Technical Lead:** Owns package boundaries, invariants, and outbox event architecture.
- **1x Senior Python Backend Engineer:** Implements source adapters, normalizers, AST parser, and rule engine.
- **1x AI Systems Engineer:** Manages local Ollama/vLLM inference, Qwen 2.5 quantization, prompt pipelines, and schema guardrails.
- **1x Cybersecurity Architect:** Implements Ed25519 PKI, Vault credentials, anti-tamper verification, and Strix AppSec scans.
- **1x QA Automation Lead:** Owns Hypothesis property tests, testcontainers PostgreSQL RLS attacks, and CI test matrices.
- **External Specialist Retainers (Mandatory Sign-off Gates):**
  - **1x Licensed Azerbaijani Tax Attorney:** Validates legal statutory accuracy and portal compliance.
  - **1x Certified Chief Accountant (DipIFR / CAP):** Validates accounting debit/credit postings and national CoA mapping.

---

## 4. Migration & Backward Compatibility Strategy

1. **Pre-Existing Static Rules:** Existing static configurations in `corebase_localization_contracts` will be migrated into initial baseline rule versions (`version: 1`) in `corebase_regulatory_rule_registry`.
2. **Historical Document Preservation:** Historical invoices and payroll records snapshot their rule versions (INV-22). Existing posted rows require zero database migration or recalculation.
3. **Phased Customer Enablement (Canary Deployments):**
   - Phase 1: Internal staging environment.
   - Phase 2: Canary deployment on 5% of consenting pilot tenants.
   - Phase 3: General multi-tenant availability with tenant-admin opt-in controls.
