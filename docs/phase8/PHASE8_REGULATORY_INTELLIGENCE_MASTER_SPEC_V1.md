# Phase 8 — Regulatory Intelligence & Automatic Compliance Updates: Master Specification V1

**Document Identifier:** `COREBASE-SPEC-PHASE8-013`  
**Status:** PROPOSED — READY FOR INDEPENDENT ARCHITECTURAL, LEGAL, TAX & SECURITY REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**GitHub Repository:** `OmarAlizada/CoreBase`  
**Base Commit Baseline:** `8f51155c7ec9991eb1f6ee0db011f2f4d09a1ea2` (Phase 7 Helpdesk V1 merged into `main`)  
**Target Execution Phase:** Phase 8 Architecture Extension (Regulatory Intelligence & Compliance Automation)  
**Governing Documents:** `docs/ARCHITECTURE.md`, ADR-0003, ADR-0008, ADR-0010, ADR-0011, ADR-0013, ADR-0017, ADR-0018, ADR-0019, ADR-0020, ADR-0021, ADR-0022  
**Proposed Architecture Decision Record:** `docs/adr/0026-regulatory-intelligence-and-automatic-compliance-updates.md`  
**Authors/Roles:** Principal ERP Architect, Senior Python Backend Engineer, Regulatory Technology Architect, Azerbaijani Accounting Systems Specialist, AI Systems Engineer, Cybersecurity Architect, Software Quality Assurance Lead  

---

## 1. Executive Summary & Purpose

CoreBase is a modular, multi-tenant, Python-first, AI-native Business Operating System and ERP platform designed to support any legitimate business model across multiple international jurisdictions through decoupled country and industry packs, without ever altering the Platform Core.

The primary commercial production target is the **Republic of Azerbaijan**, where tax laws, social insurance regulations, e-invoicing structures, and financial reporting guidelines undergo frequent, high-impact statutory amendments (notably annual Tax Code revisions by the Milli Majlis, ministerial orders, Central Bank circulars, and the phased 2026 Personal Income Tax reforms under Article 101.1-1).

### 1.1 The Core Business Challenge
In conventional ERP deployments, statutory regulatory changes impose crippling operational friction:
1. Software vendors release delayed code patches weeks or months after a law takes effect.
2. Customers must manually interpret complex legislative texts and reconfigure tax percentages, payroll formulas, deduction accounts, and declaration mappings.
3. Errors in customer configuration trigger severe state penalties, lost input VAT credits, underpaid payroll contributions, and audit sanctions.
4. Conversely, if an ERP platform attempts to blindly automate updates via opaque cloud AI, it risks generating catastrophic accounting hallucinations, corrupting historical general ledgers, or violating tenant sovereignty.

### 1.2 The CoreBase Solution: Master Regulatory Intelligence
This specification establishes the **CoreBase Regulatory Intelligence & Automatic Compliance Update System** as an official master extension to Phase 8 Accounting. The system operates on an uncompromising architectural paradigm:
- **Analyze Once, Distribute Everywhere:** A legal amendment published by an official regulatory authority is acquired, parsed, and analyzed **centrally once**. Its structured, versioned, effective-dated parameters are validated through deterministic regression suites and approved by human compliance specialists before being cryptographically signed and distributed to eligible tenant companies.
- **Zero Mandatory Commercial AI API:** The legal impact analysis runs entirely on **locally hosted open-weight AI models** (such as Qwen 2.5 14B/32B or DeepSeek-R1-Distill on local Ollama/vLLM runtimes). No mandatory subscriptions to OpenAI, Anthropic, or proprietary cloud APIs are required. CoreBase regulatory monitoring remains fully operational on-premises or air-gapped.
- **Provider-Neutral Hybrid Source Acquisition:** The system ingests statutory texts through three decoupled acquisition adapters:
  1. *Adapter A (Official API):* When official government APIs or structured open feeds exist (e.g. CBAR FX daily XML).
  2. *Adapter B (Permitted Public Web):* Lawful, polite, non-scraping retrieval from publicly accessible official legislative portals (e.g. `e-qanun.az`, `taxes.gov.az`, `maliyye.gov.az`) strictly respecting access controls and Terms of Service, with zero CAPTCHA bypassing or user impersonation.
  3. *Adapter C (Official Document Import):* Resilient manual import fallback for lawfully obtained gazettes, PDFs, and official electronic documents.
- **Rigorous Separation of Concerns (Tri-Partite Execution):**
  - *Tier 1: Deterministic Change Detection:* Hash and structural DOM/AST diffing detect raw document modifications with 0% AI involvement.
  - *Tier 2: AI-Assisted Legal Interpretation:* Local LLM extracts affected provisions, effective dates, impacted taxpayer classes, and proposed parameter deltas into strict Pydantic v2 JSON models with mandatory epistemic tags and source citations.
  - *Tier 3: Deterministic Rule Execution:* Approved rules execute exclusively via deterministic Python code using `NUMERIC(20,6)` exact arithmetic (`corebase_contracts.Money`) and effective-dated intervals (`corebase_localization_contracts.effective_dating`). **An LLM is never called at runtime to calculate accounting or tax numbers.**
- **Historical Immutability & Safety:** Existing posted journal entries are never silently modified. Rule updates apply strictly as-of their statutory effective dates (`valid_from`). Historical financial documents snapshot the exact rule version applied at posting (Invariant INV-22).

---

## 2. Regulatory Intelligence Specification Suite Map

This specification extends the existing 12 Phase 8 Accounting documents (`docs/phase8/PHASE8_*001` through `012`) with an exhaustive 10-document regulatory intelligence suite (`013` through `022`), creating a unified 22-document Phase 8 blueprint:

| Doc ID | File Name | Primary Focus & Domain |
|---|---|---|
| **013** | `PHASE8_REGULATORY_INTELLIGENCE_MASTER_SPEC_V1.md` | Executive overview, master vision, tri-partite architecture, core glossary, boundary invariants, and governance. *(This document)* |
| **014** | `PHASE8_HYBRID_SOURCE_ADAPTER_ARCHITECTURE_V1.md` | Specification of Adapter A (Official API), Adapter B (Permitted Public Web), Adapter C (Manual Import), and dynamic fail-closed source routing. |
| **015** | `PHASE8_LOCAL_AI_LEGAL_ANALYSIS_V1.md` | Local AI inference engine (Ollama/vLLM), model evaluation (Qwen 2.5 vs Llama 3.3), Pydantic v2 impact schema, epistemic tagging, anti-hallucination controls. |
| **016** | `PHASE8_REGULATORY_CHANGE_DETECTION_V1.md` | Document ingestion pipeline, canonical text normalization, SHA-256 hash diffing, AST legislative parsing, and change notification triggers. |
| **017** | `PHASE8_VERSIONED_RULE_ENGINE_V1.md` | Effective-dated rule models, parameterized vs programmatic rule boundaries, approval state machine, rollback mechanisms, and accounting contract bindings. |
| **018** | `PHASE8_AUTOMATIC_COMPLIANCE_DISTRIBUTION_V1.md` | Centralized packaging, Ed25519 cryptographic signing, release manifests, tenant eligibility evaluation, offline sync, and emergency suspension. |
| **019** | `PHASE8_REGULATORY_LEGAL_AND_SECURITY_MATRIX_V1.md` | Exhaustive Azerbaijani legal analysis (Copyright Law Art. 7, Criminal Code Ch. 30, Access to Information Law, portal ToS) and security risk matrix. |
| **020** | `PHASE8_REGULATORY_TEST_AND_ACCEPTANCE_V1.md` | Comprehensive testing strategy across 22 test dimensions: property tests, RLS attacks, AI eval benchmarks, tax regression, and circuit breaker tests. |
| **021** | `PHASE8_REGULATORY_IMPLEMENTATION_ROADMAP_V1.md` | Staged delivery plan (Stages R1 through R6), resource allocation, dependencies, release gates, and definition of done. |
| **022** | `PHASE8_REGULATORY_OPEN_QUESTIONS_V1.md` | Unresolved legal questions, administrative circular risks, specialist approval backlog, and mitigation strategies. |

---

## 3. End-to-End Regulatory Lifecycle Workflow

The following 15-step sequence defines the complete path from official legal publication to tenant financial calculation:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│             COREBASE REGULATORY INTELLIGENCE & COMPLIANCE LIFECYCLE                    │
└────────────────────────────────────────────────────────────────────────────────────────┘

  [1. OFFICIAL PUBLICATION]
  Milli Məclis / STS / Ministry of Finance / CBAR enacts statutory amendment
            │
            ▼
  [2. HYBRID SOURCE INGESTION]
  Adapter A (API), Adapter B (Permitted Web), or Adapter C (Official Import) retrieves text
            │
            ▼
  [3. CANONICAL NORMALIZATION & CHANGE DETECTION]
  Strip web noise -> Generate canonical AST -> Compute SHA-256 hash -> Detect article diff
            │
            ▼
  [4. PROVISION IDENTIFICATION]
  Isolate modified Chapter, Article, Paragraph, and Subparagraph references
            │
            ▼
  [5. LOCAL AI IMPACT ANALYSIS]
  Qwen 2.5 (Local Ollama/vLLM) evaluates old vs. new text; generates structured Pydantic JSON
            │
            ▼
  [6. EPISTEMIC TAGGING & CITATION GROUNDING]
  Label requirements: DIRECT_STATUTORY vs. AI_INTERPRETATION vs. UNVERIFIED_ASSUMPTION
            │
            ▼
  [7. RULE GENERATION & BOUNDARY CLASSIFICATION]
  Generate versioned rule draft; classify as PARAMETER_ONLY vs. PROGRAM_LOGIC_CHANGE
            │
            ▼
  [8. DETERMINISTIC FINANCIAL REGRESSION TESTING]
  Automated test runner executes 10,000+ historical & synthetic tax/accounting test fixtures
            │
            ▼
  [9. SPECIALIST MAKER-CHECKER APPROVAL]
  Licensed Azerbaijani Tax Attorney & Certified Chief Accountant sign off on rule package
            │
            ▼
  [10. CRYPTOGRAPHIC PACKAGE PACKAGING & SIGNING]
  Compile .rup container; sign manifest with Ed25519 CoreBase Compliance Authority private key
            │
            ▼
  [11. CENTRALIZED DISTRIBUTION]
  Publish signed package to CoreBase Update Service (cloud, on-premises, or air-gapped export)
            │
            ▼
  [12. TENANT ELIGIBILITY & COMPATIBILITY CHECK]
  Evaluate company attributes (jurisdiction, enterprise size, VAT status, oil vs non-oil sector)
            │
            ▼
  [13. SCHEDULED EFFECTIVE-DATE ACTIVATION]
  Rule sits in PENDING_ACTIVATION; cleanly switches to ACTIVE on statutory valid_from date
            │
            ▼
  [14. DETERMINISTIC RUNTIME EXECUTION]
  Accounting & Invoicing engines query EffectiveDatedRule; snapshot rule version into document
            │
            ▼
  [15. AUDIT IMMUTABILITY & REPORTING]
  Append audit event; notify tenant compliance officer; preserve full verification provenance
```

---

## 4. Architectural Glossary & Precise Domain Vocabulary

To guarantee clarity across legal, accounting, and engineering teams, the following standardized terminology is established:

| Term | Azerbaijani Equivalent | Definition / Architectural Meaning |
|---|---|---|
| **Regulatory Source** | *Tənzimləyici Mənbə* | An authoritative official entity or published platform issuing legally binding normative acts or financial standards. |
| **Source Adapter** | *Mənbə Adaptoru* | A software component implementing `RegulatorySourcePort` to retrieve legal publications via a specific technical protocol (API, Web, Import). |
| **Canonical Legal Document** | *Kanonik Hüquqi Sənəd* | A normalized, noise-stripped, cryptographically hashed representation of an official normative act structured into article AST nodes. |
| **Content Hash** | *Məzmun Heşi* | SHA-256 cryptographic digest of canonical legislative text used for zero-false-positive change detection. |
| **Epistemic Tag** | *Bilik Təsnifatı Qeydi* | Metadata classification on an analytical assertion distinguishing direct statute, AI interpretation, unverified assumption, or proposed logic. |
| **Parameterized Update** | *Parametrik Yenilənmə* | A regulatory change expressible purely through data parameters (e.g. tax percentage, income bracket, cashless ceiling) requiring zero code changes. |
| **Programmatic Update** | *Proqram Məntiqi Yenilənməsi* | A statutory change requiring structural Python code, database schema, or document format modifications (e.g. a new e-Qaimə document type). |
| **Regulatory Update Package (.rup)** | *Tənzimləmə Yeniləmə Paketi* | A cryptographically signed, versioned release artifact containing rule payloads, eligibility criteria, and test fixtures. |
| **Tenant Eligibility Criteria** | *Müştəri Uyğunluq Meyarları* | Predicates evaluating whether a specific legal company is subject to a regulatory rule based on enterprise size, turnover, sector, and VAT status. |
| **Effective Interval** | *Qüvvədə Olma İntervalı* | A half-open temporal interval `[valid_from, valid_to)` defining exactly when a regulatory rule version has legal force. |
| **Document Rule Snapshot** | *Sənəd Qayda Şəkli* | An immutable record of the exact rule ID, version number, and payload stored directly on a financial document at posting time (INV-22). |
| **Emergency Suspension** | *Təcili Dayandırma (Kill-Switch)* | An administrative security mechanism to immediately revoke an erroneous rule across tenants without database corruption. |
| **Provenance Record** | *Mənşə Qeydi* | Immutable cryptographic and contextual audit trail verifying the source URL, gazette issue, retriever, timestamp, and signature of a legal text. |

---

## 5. Architectural Invariants & Non-Negotiable Boundaries

The design of the Regulatory Intelligence system strictly adheres to the foundational invariants in `docs/ARCHITECTURE.md` (§3) and establishes five dedicated regulatory invariants:

- **INV-01 (Domain Neutral Core) & INV-02 (Country Neutral Core):** Platform Core (`corebase_core`) contains zero regulatory monitoring, Azerbaijani tax formulas, or legal portal URLs. All regulatory intelligence logic sits in dedicated extension packages (`corebase_regulatory_*`).
- **INV-03 & ADR-0020 (Tenant Isolation & Relational Integrity):** All regulatory tables maintaining tenant-specific rule activations carry `tenant_id uuid NOT NULL`, forced PostgreSQL RLS, and composite foreign keys `(rule_activation_id, tenant_id) REFERENCES tenant_rule_activations(id, tenant_id)`. Central regulatory rules and document repositories are strictly global/system-level reference data.
- **INV-05 & ADR-0011 (AI Risk Governance):** Local AI models act strictly as untrusted analytical advisors (Risk Class: HIGH / CRITICAL). The AI runtime can never post journal entries, modify active production tax rates, or distribute updates autonomously.
- **INV-07 (Verified Country Integrations):** Country integrations and regulatory sources are never invented. Data acquisition occurs strictly through verified official documentation, authorized interfaces, or permitted public feeds cited in `SOURCES.md`.
- **INV-08 (Audited Business State Changes):** Every rule ingestion, impact analysis, approval, packaging, tenant deployment, activation, and revocation generates a structured audit event in the immutable `audit_events` ledger.
- **INV-09 (Zero Floating-Point Arithmetic):** All statutory financial thresholds (e.g. 200,000 AZN VAT ceiling, 2,500 AZN payroll tier) and calculated tax rates are represented as `NUMERIC(20,6)` in PostgreSQL and `corebase_contracts.Money` / `Decimal` in Python.
- **INV-17 (Deterministic Truth):** Financial truth is calculated exclusively by deterministic code. AI outputs enter the system only as untrusted drafts requiring specialist verification.
- **INV-18 (Append-Only Ledgers):** Posted financial ledgers are immutable. A regulatory rule update never mutates past journal entries. Corrections for prior periods follow standard accounting standards (IAS 8 / Accounting Law).
- **INV-22 (Effective-Dated Fiscal Rules):** Rules carry strict validity intervals. Historical documents snapshot the rule version applied at posting and are never re-evaluated under newer rules.

### Dedicated Regulatory Invariants:
- **REG-INV-01 (Tri-Partite Isolation):** Source change detection, AI impact analysis, and runtime rule execution must remain three physically decoupled stages. Failure in the local AI engine cannot halt active rule execution or corrupt source hashing.
- **REG-INV-02 (Centralized Analysis, Decentralized Execution):** A legislative amendment is analyzed by local AI once at the compliance authority hub. Customer environments execute only validated, cryptographically signed update packages.
- **REG-INV-03 (Fail-Closed Source Lawfulness):** If the legal right to access a regulatory source via automated web means is uncertain, the system must immediately fail closed and route exclusively to manual document import. Bypassing access controls, CAPTCHAs, or rate limits is strictly forbidden.
- **REG-INV-04 (Mandatory Specialist Maker-Checker):** No regulatory rule package affecting tax calculations, payroll deductions, or financial reporting can be distributed or activated without recorded cryptographic sign-off from both a licensed tax attorney and a certified chief accountant.
- **REG-INV-05 (Deterministic Rule Reproducibility):** Given an identical date and company context, the Versioned Rule Engine must yield byte-identical calculation parameters and account mappings across all test and production environments.

---

## 6. Review Gates & Governance

General availability of the Regulatory Intelligence & Automatic Compliance Update System requires formal written approval from four independent authorities:

1. **Enterprise Architecture Review:** Validation of package modularity, Pydantic v2 schemas, event outbox integration, and strict adherence to Platform Core isolation.
2. **Licensed Tax & Legal Counsel Review:** Verification of statutory citations (Tax Code, Law on Accounting, Law on Normative Legal Acts, Copyright Law Art. 7, Criminal Code Ch. 30) and compliance of automated web adapters with portal terms.
3. **Professional Accounting & Audit Review:** Sign-off by certified Azerbaijani accountants (DipIFR / CAP / CIPA) on parameterized tax brackets, payroll formulas, VAT deposit account handling, and historical ledger immutability.
4. **Information Security & Cryptography Review:** Audit of Ed25519 package signing, Vault credential isolation, air-gapped update verification, and resistance of the change detection pipeline to injection attacks.

---

## 7. Master Specification Document Status

This document constitutes Document 013 of the CoreBase Phase 8 Architecture Specification Suite. Technical implementations will proceed strictly in accordance with the roadmap defined in `docs/phase8/PHASE8_REGULATORY_IMPLEMENTATION_ROADMAP_V1.md` following formal acceptance of this specification suite.
