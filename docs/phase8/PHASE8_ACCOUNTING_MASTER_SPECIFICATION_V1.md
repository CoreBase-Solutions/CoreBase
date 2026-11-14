# Phase 8 — Accounting & Financial Management: Master Specification V1

**Document Identifier:** `COREBASE-SPEC-PHASE8-001`  
**Status:** PROPOSED — READY FOR INDEPENDENT ARCHITECTURAL, ACCOUNTING, TAX & LEGAL REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**GitHub Repository:** `OmarAlizada/CoreBase`  
**Base Commit Baseline:** `8f51155c7ec9991eb1f6ee0db011f2f4d09a1ea2` (Phase 7 Helpdesk V1 merged into `main`)  
**Target Execution Phase:** Phase 8 (Executed per ADR-0019 and ADR-0022 roadmap sequencing)  
**Authors/Roles:** Principal ERP Architect, Senior Accounting Systems Engineer, Financial Software Security Architect, Regulatory Integration Analyst  

---

## 1. Executive Summary & Purpose

CoreBase is an enterprise-grade, multi-tenant, modular Business Operating System and ERP platform designed to support any legitimate business model across international jurisdictions through decoupled extension packs, without ever altering the Platform Core.

The objective of **Phase 8 (Accounting & Financial Management)** is to provide an enterprise-grade double-entry accounting engine and comprehensive financial management capability. The primary production localization target is the **Republic of Azerbaijan**, enabling Azerbaijani legal entities (LLC/MMC, JSC/ASC/QSC) and sole proprietors (*fərdi sahibkar*) to run compliant, end-to-end statutory and management accounting directly within CoreBase. Concurrently, the accounting core is architected with strict mathematical and architectural decoupling to support global extensibility (e.g., Estonia, Germany, Turkey, Georgia, UAE) through versioned country localization packages.

This master specification serves as the authoritative blueprint for Phase 8. In strict accordance with the project charter:
- **This is a specification and research artifact, not an implementation.** No production database migrations, business application code, or destructive operations are executed during this specification phase.
- **Financial correctness, lawful operation, security, tenant isolation, and auditability are release-blocking requirements.**
- **No unverified government APIs or invented tax laws are tolerated.** All legal rules, tax brackets, filing deadlines, and integration mechanisms are substantiated by authoritative citations or explicitly catalogued in the open verification backlog.

---

## 2. Document Suite Map

The Phase 8 specification suite is structured into 22 coherent documents located in `docs/phase8/`, divided into the Core Accounting Suite (Documents 001–012) and the Regulatory Intelligence & Compliance Automation Extension Suite (Documents 013–022):

### Part I: Core Accounting & Financial Management Suite (001–012)
| Document | File Name | Primary Focus & Domain |
|---|---|---|
| **001** | `PHASE8_ACCOUNTING_MASTER_SPECIFICATION_V1.md` | Executive overview, vision, scope, governance, core glossary, and master boundaries. |
| **002** | `PHASE8_ACCOUNTING_ARCHITECTURE_V1.md` | Core vs. Localization architecture, package decomposition, module integration, invariants. |
| **003** | `PHASE8_AZERBAIJAN_COMPLIANCE_MATRIX_V1.md` | Exhaustive legal & tax matrix (Tax Code, Law on Accounting, Social Insurance, Cashless Law). |
| **004** | `PHASE8_GOVERNMENT_INTEGRATION_FEASIBILITY_V1.md` | Technical feasibility study of e-Qaimə, e-Taxes, ASAN İmza, SİMA, CBAR FX, and Customs. |
| **005** | `PHASE8_E_QAIME_LIFECYCLE_V1.md` | Detailed e-Qaimə invoice lifecycle, XML schema mapping, offline signing, portal sync. |
| **006** | `PHASE8_FINANCIAL_DATA_MODEL_V1.md` | Relational database schema, composite tenant FKs, append-only ledgers, RLS policies. |
| **007** | `PHASE8_API_AND_EVENTS_V1.md` | FastAPI endpoint contracts, Pydantic v2 schemas, domain event catalog, outbox consumers. |
| **008** | `PHASE8_SECURITY_AND_AUDIT_V1.md` | Segregation of duties, maker-checker posting, hash chaining, vault credentials, fraud controls. |
| **009** | `PHASE8_UI_UX_INFORMATION_ARCHITECTURE_V1.md` | Navigation domains, role workspaces, progressive disclosure, bilingual UI (AZ/EN). |
| **010** | `PHASE8_TEST_AND_ACCEPTANCE_STRATEGY_V1.md` | Unit tests, Hypothesis property tests, RLS attack suites, concurrency, tax date tests. |
| **011** | `PHASE8_IMPLEMENTATION_ROADMAP_V1.md` | Staged delivery plan (Phases 8.1 through 8.5), dependency graph, staffing and release gates. |
| **012** | `PHASE8_OPEN_QUESTIONS_AND_RISKS_V1.md` | Unresolved legal questions, external API uncertainties, risk log, validation backlog. |

### Part II: Regulatory Intelligence & Automatic Compliance Update Extension Suite (013–022)
| Document | File Name | Primary Focus & Domain |
|---|---|---|
| **013** | `PHASE8_REGULATORY_INTELLIGENCE_MASTER_SPEC_V1.md` | Master vision, tri-partite model, 15-step lifecycle, glossary, invariants, and governance. |
| **014** | `PHASE8_HYBRID_SOURCE_ADAPTER_ARCHITECTURE_V1.md` | Adapter A (Official API), Adapter B (Permitted Web), Adapter C (Import), and fail-closed routing. |
| **015** | `PHASE8_LOCAL_AI_LEGAL_ANALYSIS_V1.md` | Zero paid AI API mandate, local open-weight model eval (Qwen 2.5), 12-element Pydantic schema. |
| **016** | `PHASE8_REGULATORY_CHANGE_DETECTION_V1.md` | Anti-layout noise normalization, hierarchical legislative AST parser, SHA-256 node diffing. |
| **017** | `PHASE8_VERSIONED_RULE_ENGINE_V1.md` | Effective-dated rule models, parameterized vs programmatic boundaries, ledger immutability. |
| **018** | `PHASE8_AUTOMATIC_COMPLIANCE_DISTRIBUTION_V1.md` | Centralized packaging, Ed25519 signatures, tenant eligibility resolution, offline synchronization. |
| **019** | `PHASE8_REGULATORY_LEGAL_AND_SECURITY_MATRIX_V1.md` | Azerbaijani law (Copyright Art. 7, Criminal Code Ch. 30, Database Law, portal ToS), AppSec controls. |
| **020** | `PHASE8_REGULATORY_TEST_AND_ACCEPTANCE_V1.md` | Verification matrix across 22 dimensions, Hypothesis property regression, DoD sign-off gates. |
| **021** | `PHASE8_REGULATORY_IMPLEMENTATION_ROADMAP_V1.md` | Phased delivery plan (Stages R1 to R6), resource allocation, dependencies, and release gates. |
| **022** | `PHASE8_REGULATORY_OPEN_QUESTIONS_V1.md` | Unresolved statutory circulars, operational risks, specialist verification backlog, and governance. |

---

## 3. Scope Boundaries: Long-Term vs. Azerbaijan vs. Phase 8 Baseline

To prevent scope creep while maintaining a cohesive architectural vision, the functionality is divided into three distinct horizons:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                       HORIZON 3: COMPLETE LONG-TERM VISION                  │
│  Multi-GAAP Parallel Ledgers, Advanced Treasury Management, Global Cross-   │
│  Border Consolidation, Automated Tax Filing APIs (Global), AI Autonomous    │
│  Continuous Audit, Industry Specializations (Banking, Insurance, Oil & Gas) │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
┌──────────────────────────────────────▼──────────────────────────────────────┐
│                    HORIZON 2: AZERBAIJAN FULL LOCALIZATION                  │
│  e-Qaimə Batch Integration, Unified Tax Declaration (Muzdlu İşlə Əlaqədar   │
│  Vahid Bəyannamə), Monthly VAT Declaration, Annual Profit Tax Declaration,  │
│  National Chart of Accounts (VHP), Cashless Settlements Law Enforcement     │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
┌──────────────────────────────────────▼──────────────────────────────────────┐
│             HORIZON 1: PHASE 8 PRODUCTION-READY MINIMUM BASELINE            │
│  Immutable Double-Entry General Ledger, Chart of Accounts, Subledgers       │
│  (AR/AP), Invoicing & Credit Notes, Offline e-Qaimə XML Generation & Sync,  │
│  CBAR FX Official Rates, Cash/Bank Accounts & Basic Reconciliation,         │
│  Payroll Journal Integration, Trial Balance, Balance Sheet & P&L Statements │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 3.1 In-Scope for Phase 8 Production Baseline
1. **Double-Entry General Ledger Engine:** Enforcing strict debit/credit mathematical balancing, immutable append-only transaction lines, and deterministic multi-currency conversion.
2. **Standard & Localized Chart of Accounts:** Hierarchical account definitions supporting both standard operational accounts and the Azerbaijani Single Chart of Accounts (*Vahid Hesablar Planı - VHP*).
3. **Accounts Receivable (AR) & Accounts Payable (AP):** Customer/vendor subledgers, invoices, credit/debit notes, payment matching, and aging reports.
4. **Azerbaijan e-Qaimə Document Subsystem:** Official XML document generation, schema validation, manual/offline signing container preparation, and portal import/export synchronization.
5. **Tax Accounting Engine (Azerbaijan):** VAT tracking (standard 18%, 0%, exempt), VAT deposit account (*ƏDV depozit hesabı*) reconciliation, corporate profit tax advance allocations, and simplified tax calculations.
6. **Statutory Payroll Accounting:** Automatic payroll journal creation reflecting non-oil/gas and oil/gas tax brackets (effective 2026 amendments to Tax Code Article 101.1-1), mandatory social insurance (MDSS), unemployment insurance, and compulsory medical insurance (İTS).
7. **Cash & Bank Management:** Cash registers (*kassa*), bank account transactions, official CBAR daily exchange rate synchronization (`cbar.az`), and bank statement reconciliation.
8. **Fixed Assets & Depreciation:** Asset registry, capital expenditure recording, straight-line and declining-balance depreciation schedules, and tax vs. accounting depreciation variance tracking.
9. **Inventory & Cost of Goods Sold (COGS) Integration:** Real-time periodic or perpetual inventory journalization based on events emitted by `corebase_inventory` (Phase 6).
10. **Financial Period Close & Reporting:** Fiscal period locking, closing entries, Trial Balance (*Dövriyyə-Qalıq Cədvəli*), Balance Sheet (*Mühasibat Balansı*), Profit & Loss Statement (*Mənfəət və Zərər haqqında Hesabat*), and Cash Flow Statement (*Pul Vəsaitlərinin Hərəkəti haqqında Hesabat*).

### 3.2 Out-of-Scope for Phase 8 Initial Baseline (Deferred to Future Releases)
1. Direct, automated machine-to-machine REST API submission of e-Qaimə or tax declarations to the State Tax Service (due to absence of public authenticated government REST APIs; deferred until official bilateral gateway access is granted).
2. Autonomous AI posting to ledgers (strictly prohibited by Architectural Invariant INV-01, INV-05, and INV-17).
3. Multi-entity intercompany cross-border consolidation with automatic elimination entries (planned for Phase 8.5 / Phase 12).
4. Direct SWIFT / host-to-host bank integration (deferred until Open Finance regulations and CBAR API licensing mature).

---

## 4. Glossary & Domain Vocabulary

To ensure semantic precision across engineering, accounting, and compliance teams, the following standard terminology is enforced across all Phase 8 artifacts:

| Term | Azerbaijani Equivalent | Definition / Architectural Meaning |
|---|---|---|
| **Account** | *Hesab* | A categorized financial bucket in the Chart of Accounts with a unique code, name, normal balance (Debit/Credit), and financial statement classification. |
| **Chart of Accounts (CoA)** | *Hesablar Planı* | The complete structured listing of accounts utilized by a legal entity for recording financial transactions. |
| **Journal Entry** | *Jurnal Qeydi / Mühasibat Qeydiyyatı* | A formal accounting document recording a financial transaction, consisting of balanced debit and credit journal lines. |
| **Journal Line** | *Sub-qeyd / Provodka sətri* | An individual debit or credit entry within a Journal Entry, specifying an account, currency amount, base amount, and dimensions. |
| **General Ledger (GL)** | *Baş Kitab* | The master repository of all posted financial transactions aggregated by account. |
| **Subledger** | *Köməkçi Kitab / Analitik Uçot* | A detailed ledger tracking granular subsidiary transactions (e.g., Accounts Receivable per customer, Accounts Payable per vendor) that roll up to a GL control account. |
| **Trial Balance** | *Dövriyyə-Qalıq Cədvəli (DQC)* | A worksheet listing the debit and credit balances of all general ledger accounts at a specific point in time to verify mathematical equilibrium. |
| **Balance Sheet** | *Mühasibat Balansı* | Financial statement reporting assets, liabilities, and shareholder equity at a specific date. |
| **Income Statement / P&L** | *Mənfəət və Zərər haqqında Hesabat* | Financial statement reporting revenues, expenses, and net profit/loss over an accounting period. |
| **e-Qaimə Faktura** | *Elektron Qaimə-Faktura* | The official electronic tax invoice required by the State Tax Service of Azerbaijan under Article 71-1 of the Tax Code. |
| **TIN / VOEN** | *VÖEN (Vergi Ödəyicisinin Eyniləşdirmə Nömrəsi)* | The 10-digit Taxpayer Identification Number issued to legal entities and individual entrepreneurs in Azerbaijan. |
| **VAT Deposit Account** | *ƏDV Depozit Hesabı* | A dedicated sub-account in the State Treasury through which all VAT settlements between VAT payers must be executed. |
| **Cashless Settlements Law** | *Nağdsız hesablaşmalar haqqında Qanun* | Law No. 461-VQ restricting physical cash transactions and establishing mandatory electronic/bank settlement thresholds. |
| **Effective Dating** | *Qüvvəyə Minmə Tarixi* | Architectural pattern where legal rules, tax rates, and configurations carry explicit validity intervals `[start_date, end_date)` to ensure historical reproducibility. |
| **Document Rule Snapshot** | *Qayda Şəkli / Snapshot* | Persisted copy of the exact legal and tax rule versions evaluated at the moment a financial document was posted (Invariant INV-22). |
| **Maker-Checker Control** | *Tərtibçi-Təsdiqləyici İdarəetməsi* | Segregation of duties pattern where the user creating a financial document cannot be the sole user approving or posting it. |

---

## 5. Architectural Compliance & Existing Invariants

The design of Phase 8 directly honors all Architectural Invariants established in `docs/ARCHITECTURE.md` (§3) and confirmed by ADRs 0001–0022:

- **INV-01 (Domain Neutral Core):** Platform Core (`corebase_core`) contains zero accounting, industry, or country logic.
- **INV-02 (Country Neutral Core):** The Core contains no Azerbaijani tax rates, TIN validators, or e-Qaimə XML structures. All country logic resides strictly in `corebase_accounting_az`, `corebase_tax_az`, and `corebase_einvoice_az`.
- **INV-03 & ADR-0020 (Tenant Isolation & Relational Integrity):** All financial tables carry `tenant_id uuid NOT NULL`, PostgreSQL Row-Level Security (RLS) is forced, and every child table maintains composite foreign keys `(parent_id, tenant_id) REFERENCES parent(id, tenant_id)`.
- **INV-07 (Verified Government Integrations Only):** No unofficial, scraped, or private endpoints are used. Unverified APIs fall back to safe, signed offline file exchanges.
- **INV-08 (Audited Financial State Changes):** Every financial creation, update, approval, posting, reversal, and export emits a structured audit event to the append-only `audit_events` table.
- **INV-09 (Zero Floating-Point Arithmetic):** Monetary amounts are stored as `NUMERIC(20,6)` in PostgreSQL and represented as integer minor units with explicit rounding modes via the `Money` value object (`packages/python/corebase_contracts/money.py`).
- **INV-10 (Zero Re-Entry Principle):** Financial data flows seamlessly: Sales Quote → Sales Order → Delivery Order → Customer Invoice → Journal Entry → e-Qaimə without retyping data.
- **INV-17 (Deterministic Truth):** Financial truth is calculated exclusively by deterministic code. AI outputs enter the system only as untrusted drafts requiring human review.
- **INV-18 (Append-Only Ledgers):** Posted journal entries and financial ledgers cannot be edited or deleted (`UPDATE` and `DELETE` revoked from `corebase_app`). Corrections are executed exclusively via reversing entries.
- **INV-22 (Effective-Dated Fiscal Rules):** Tax rates and payroll rules carry versioned effective dates. Historical invoices snapshot the rule version applied at posting and are never recomputed under newer rules.

---

## 6. Review Gates & Governance

Before any implementation work begins, Phase 8 requires formal sign-off from four distinct authorities:

1. **Enterprise Architecture Review:** Approval of package decomposition, database schema, event contracts, and composite FK invariants.
2. **Professional Accounting Review:** Verification of debit/credit rules, Chart of Accounts hierarchy, subledger reconciliation logic, and closing procedures by certified Azerbaijani accountants (DipIFR / CAP / CIPA).
3. **Tax & Legal Compliance Review:** Validation of Tax Code citations, 2026 payroll tax amendments, VAT deposit account rules, and Cashless Law limits by a licensed Azerbaijani tax attorney.
4. **Financial Security Architecture Review:** Verification of maker-checker controls, cryptographic audit hashing, secret management, and external integration threat models.

---

## 7. Master Specification Document Status

This document is submitted as part of the complete Phase 8 documentation suite. Implementation of Phase 8 will strictly follow the staged roadmap set forth in `docs/phase8/PHASE8_IMPLEMENTATION_ROADMAP_V1.md` upon formal acceptance of this specification suite.
