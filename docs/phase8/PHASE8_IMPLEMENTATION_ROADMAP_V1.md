# Phase 8 — Implementation Roadmap & Delivery Plan V1

**Document Identifier:** `COREBASE-ROADMAP-PHASE8-011`  
**Status:** PROPOSED — DELIVERY & DEPENDENCY BLUEPRINT  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Governing ADRs:** ADR-0019 (Sequencing Amendment), ADR-0022 (Executed Phase Numbering)  

---

## 1. Phased Staging Overview

To manage complexity, ensure test-driven verification, and deliver immediate business value, Phase 8 is partitioned into **five sequential, dependency-ordered sub-phases**:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                       PHASE 8 STAGED IMPLEMENTATION GRAPH                   │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   [Phase 8.1: Accounting Core & Ledger]                                     │
│   - Double-entry engine, General Ledger, Chart of Accounts, Period Locking │
│                                  │                                          │
│                                  ▼                                          │
│   [Phase 8.2: Azerbaijan Statutory Accounting & Tax Localization]           │
│   - National CoA (VHP), VAT Engine, Deposit Account, Cashless Law, CBAR FX │
│                                  │                                          │
│                                  ▼                                          │
│   [Phase 8.3: e-Qaimə Subsystem & Digital Signature Workflows]              │
│   - XML generation, XSD validation, AsanDoc/SİMA offline signing, Portal ack│
│                                  │                                          │
│                                  ▼                                          │
│   [Phase 8.4: Payroll, Banking, Fixed Assets & Inventory Integration]       │
│   - 2026 PIT reform, MDSS/ITS, Bank reconciliation, COGS posting, Assets   │
│                                  │                                          │
│                                  ▼                                          │
│   [Phase 8.5: Financial Statements, Automation & Extensibility Hardening]   │
│   - Balance Sheet, P&L, DQC, Maker-Checker rules, Multi-country test harness│
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Sub-Phase Deliverables & Definition of Done

### Phase 8.1 — Global Accounting Core & General Ledger
- **Primary Package:** `corebase_accounting`
- **Scope:**
  - Double-entry balance calculation engine (`debit == credit`).
  - Account, Journal, Fiscal Year, and Fiscal Period models with forced PostgreSQL RLS.
  - Append-only `accounting_entries` and `accounting_entry_lines` tables (UPDATE/DELETE revoked).
  - Basic currency translation and Money value object integration (`NUMERIC(20,6)`).
  - Period soft-locking and hard-closing controls.
- **Exit Criteria / DoD:**
  - 10,000 Hypothesis property runs prove zero balance errors.
  - RLS attack suite proves cross-tenant ledger queries return 0 rows.
  - All unit and integration tests passing in CI.

### Phase 8.2 — Azerbaijan Statutory Accounting & Tax Localization
- **Primary Packages:** `corebase_accounting_az`, `corebase_tax_az`, `corebase_government_integrations_az`
- **Scope:**
  - Single Chart of Accounts (*Vahid Hesablar Planı - VHP*) seed templates (Classes 1–9).
  - Effective-dated VAT Engine (standard 18%, 0%, exempt).
  - VAT Deposit Account (*ƏDV depozit hesabı*) dual-disbursement payment workflow.
  - Law on Cashless Settlements (*Nağdsız hesablaşmalar*) hard-stop validator (15,000 / 30,000 AZN limits).
  - Automated daily CBAR official exchange rate puller (`cbar.az/currencies/DD.MM.YYYY.xml`).
- **Exit Criteria / DoD:**
  - Cashless quota breach tests block non-compliant cash payouts.
  - Daily CBAR XML ingestion passes offline fixture and error recovery tests.
  - All statutory tax rates verified by external tax consultant.

### Phase 8.3 — e-Qaimə Subsystem & Electronic Document Integration
- **Primary Package:** `corebase_einvoice_az`
- **Scope:**
  - Implementation of all 9 official e-Qaimə document types (`EQ-01` to `EQ-09`).
  - XML payload generation adhering to official State Tax Service schemas.
  - Schema validation engine using Python `lxml` against official XSDs.
  - Packaging engine creating `.edoc` / `.adoc` containers compatible with AsanDoc.
  - Portal acknowledgment synchronization API (recording official STS Serie & Number).
- **Exit Criteria / DoD:**
  - 100% of test fixture invoices generate valid XML passing XSD validation.
  - AsanDoc container exports test-signed successfully with test certificates.
  - Invoice adjustment (EQ-06) and cancellation (EQ-07) workflows proven end-to-end.

### Phase 8.4 — Statutory Payroll, Banking, Fixed Assets & Inventory Accounting
- **Primary Packages:** `corebase_payroll_az`, `corebase_accounting`
- **Scope:**
  - 2026 Personal Income Tax reform calculator (Article 101.1-1: 3% / 10% / 14% tiers).
  - Mandatory State Social Insurance (MDSS: 25% / 21% tiers), Unemployment (0.5% + 0.5%), and Health Insurance (İTS: 1% / 0.5%).
  - Automated GL payroll journal posting (debiting expenses, crediting tax and net pay liabilities).
  - Bank statement parser (MT940 / CAMT.053) and open item reconciliation engine.
  - Fixed Asset registry with straight-line and tax-depreciation variance tracking.
  - Event consumer for `corebase.inventory.stock.moved` recording COGS and stock movements.
- **Exit Criteria / DoD:**
  - Historical 2025 payruns and 2026 payruns calculate exact statutory amounts.
  - Bank statement reconciliation matches 100% of test transactions.
  - Inventory stock issue correctly balances against inventory asset and COGS expense.

### Phase 8.5 — Financial Statements, Reporting & Extensibility Hardening
- **Primary Packages:** `corebase_accounting`, `corebase_accounting_az`
- **Scope:**
  - Automated generation of Trial Balance (*Dövriyyə-Qalıq Cədvəli*), Balance Sheet (*Mühasibat Balansı*), and P&L Statement (*Mənfəət və Zərər Hesabatı*).
  - Segregation of Duties (SoD) maker-checker approval workflows on financial postings.
  - Localization contract test harness proving that adding country pack N+1 (e.g. `corebase_accounting_de`) requires zero core modifications (ADR-0013).
  - Comprehensive performance benchmark under 1,000,000 ledger transactions.
- **Exit Criteria / DoD:**
  - Financial statements reconcile to zero variance against test trial balance.
  - CoreBase passes all 22 Architectural Invariant proofs (INV-01 to INV-22).
  - Final Independent Architectural, Accounting, and Security Review Sign-off.

---

## 3. Resource & Staffing Assumptions

Achieving this delivery roadmap requires the following dedicated engineering and specialist team:
- **1x Principal ERP Architect / Lead Backend Engineer:** Owns core ledger, double-entry engine, and API boundaries.
- **1x Senior Accounting Systems Engineer:** Owns subledger reconciliation, reporting engines, and CoA.
- **1x Application Security Engineer:** Owns RLS policies, audit chaining, vault secrets, and attack suites.
- **1x Senior Frontend Engineer:** Owns bilingual UI/UX, progressive navigation, and accessibility.
- **1x QA Automation Specialist:** Owns Hypothesis property tests and PostgreSQL test harness.
- **1x Certified Azerbaijani Tax Consultant / Chief Accountant (External Advisor):** Validates tax formulas, payroll legislation, and statutory reporting formats.

---

## 4. Minimum Production-Ready Release vs. Future Horizon

To prevent delay in delivering business value, the release strategy distinguishes between the **Minimum Production Baseline (V1.0)** and future extensions:

| Capability Domain | Phase 8 Baseline (V1.0) | Horizon 2 (V1.5) | Horizon 3 (V2.0+) |
|---|---|---|---|
| **e-Qaimə Submission** | Validated XML Export & Portal Sync | SİMA Cloud Signing Direct Push | Bilateral STS Machine REST API |
| **Banking** | MT940 / CAMT.053 Statement Import | Bank CSV auto-matching rules | CBAR Open Finance Live API |
| **Tax Declarations** | Structured Reports for Portal Entry | BTP Package File Compiler | Direct Electronic Filing (if permitted) |
| **Multi-Company** | Multi-company within single tenant | Intercompany manual clearing entries | Automated Cross-Border Elimination |
| **AI Capabilities** | None (Deterministic Code Only) | L2 Draft OCR Invoice Extraction | Automated Reconciliation Suggestions |
