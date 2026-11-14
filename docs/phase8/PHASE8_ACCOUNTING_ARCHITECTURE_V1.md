# Phase 8 — Accounting & Financial Management: Architecture Specification V1

**Document Identifier:** `COREBASE-ARCH-PHASE8-002`  
**Status:** PROPOSED — READY FOR INDEPENDENT ARCHITECTURAL REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Target Packages:** `corebase_accounting`, `corebase_accounting_az`, `corebase_tax_az`, `corebase_einvoice_az`, `corebase_payroll_az`, `corebase_government_integrations_az`  

---

## 1. Architectural Philosophy: The Two-Tier Ledger Architecture

CoreBase separates accounting into two strictly decoupled layers:
1. **The Global Accounting Core (`corebase_accounting`):** Genuinely country-neutral, domain-neutral mathematical and transactional engine. Implements double-entry mechanics, journal models, multi-currency ledger structures, period closing, audit logging, and subledger reconciliation interfaces.
2. **The Country Localization Layer (e.g., `corebase_accounting_az`, `corebase_tax_az`, `corebase_einvoice_az`):** Implements country-specific statutory rules, chart-of-accounts templates, tax engines, regulatory document formats, electronic signatures, and government interfaces behind formal port protocols defined in `corebase_localization_contracts`.

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                                    STANDARD ERP MODULES                                │
│   Sales (Phase 4)   │   Purchase (Phase 5)   │   Inventory (Phase 6)   │   CRM / Help  │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │ Domain Events / Service Facades
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        GLOBAL ACCOUNTING CORE (corebase_accounting)                     │
│  - Double-Entry Posting Engine               - Subledger Reconciliation (AR / AP)      │
│  - General Ledger & Journal Line Aggregators - Currency Translation & Revaluation      │
│  - Fiscal Calendar & Period Lock Engine      - Append-Only Balance Verification Engine │
│  - Financial Reporting Engine (BS, P&L, TB)  - Maker-Checker Financial Gatekeeper      │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │ Implements Ports / Subscribes via Contracts
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                         AZERBAIJAN LOCALIZATION PACKAGES (AZ PACK)                     │
│  ┌──────────────────────┐  ┌──────────────────────┐  ┌───────────────────────────────┐ │
│  │ corebase_account._az │  │   corebase_tax_az    │  │     corebase_einvoice_az      │ │
│  │ - National CoA (VHP) │  │ - VAT & Deposit Acc  │  │ - e-Qaimə XML Generator       │ │
│  │ - Statutory Books    │  │ - Profit Tax Rules   │  │ - XSD Validator               │ │
│  │ - Cashless Law Guard │  │ - Simplified Regime  │  │ - Offline Signer (.edoc/.adoc)│ │
│  └──────────────────────┘  └──────────────────────┘  └───────────────────────────────┘ │
│  ┌──────────────────────┐  ┌─────────────────────────────────────────────────────────┐ │
│  │ corebase_payroll_az  │  │         corebase_government_integrations_az             │ │
│  │ - PIT 2026 Brackets  │  │ - CBAR Official Daily FX Rate Puller (`cbar.az`)        │ │
│  │ - MDSS / ITS / Unemp │  │ - ASAN İmza / SİMA Push Signing Handlers                │ │
│  └──────────────────────┘  └─────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

This strict decoupling ensures that adding a new country localization (e.g., Germany `corebase_accounting_de`, Estonia `corebase_accounting_ee`, Turkey `corebase_accounting_tr`) requires **zero modifications** to `corebase_accounting` or Platform Core, satisfying **Invariant INV-02** and passing the **Localization Acceptance Test** (ADR-0013).

---

## 2. Package Decomposition & Responsibilities

### 2.1 Package Manifest & Dependency Graph

In accordance with Python packaging conventions in `packages/python/`:

| Package Directory | Layer / Tier | Direct Dependencies | Prohibited Imports (Enforced by Boundary Linter) |
|---|---|---|---|
| `corebase_accounting` | Standard Business Module | `corebase_core`, `corebase_contracts`, `corebase_business_foundation`, `corebase_localization_contracts` | Any country pack (`*_az`, `*_de`), concrete ERP modules (`corebase_sales`, etc.) |
| `corebase_accounting_az` | Country Pack (Azerbaijan) | `corebase_accounting`, `corebase_localization_contracts`, `corebase_business_foundation`, `corebase_core` | `corebase_sales`, `corebase_purchase`, `corebase_inventory`, `corebase_helpdesk` |
| `corebase_tax_az` | Country Pack (Azerbaijan) | `corebase_accounting`, `corebase_localization_contracts`, `corebase_contracts` | Other country tax packs |
| `corebase_einvoice_az` | Country Pack (Azerbaijan) | `corebase_accounting_az`, `corebase_tax_az`, `corebase_contracts`, `corebase_core` | Core platform internals |
| `corebase_payroll_az` | Country Pack (Azerbaijan) | `corebase_accounting`, `corebase_tax_az`, `corebase_business_foundation`, `corebase_contracts` | External non-adapter network libraries |
| `corebase_government_integrations_az` | Integration Adapter | `corebase_integration_contracts`, `corebase_core`, `corebase_contracts` | Direct DB writes to foreign schemas |

### 2.2 Detailed Package Responsibilities

#### A. `corebase_accounting` (Platform Global Accounting Engine)
- **Account Ledger & Journal Line Maintenance:** Append-only tables `accounting_journals`, `accounting_entries`, `accounting_entry_lines`.
- **Double-Entry Balance Enforcement:** Evaluates debit/credit balance across all line items per entry in both transaction currency and functional base currency before persisting.
- **Posting Workflow Engine:** Manages draft, pending approval, posted, and reversed states.
- **Subledger Reconciliation:** Matches payment lines to invoices; manages open items for Accounts Receivable (AR) and Accounts Payable (AP).
- **Multi-Currency & FX Engine:** Manages functional currency per company; tracks realized and unrealized foreign exchange gains and losses.
- **Period Close & Fiscal Year Lock:** Enforces hard closing and soft closing of accounting periods per branch/company; prevents posting to locked periods.
- **Financial Reporting Foundation:** Aggregates trial balances, balance sheets, income statements, and general ledger transaction statements.

#### B. `corebase_accounting_az` (Azerbaijan Statutory Accounting)
- **National Chart of Accounts (Vahid Hesablar Planı - VHP):** Full hierarchical implementation of the standard 3-digit and sub-account structure approved by the Ministry of Finance.
- **Statutory Book Generators:** Formats General Ledger (*Baş Kitab*), Journal Book (*Jurnal-Order*), Cash Book (*Kassa Kitabı*), and Trial Balance (*Dövriyyə-Qalıq Cədvəli*).
- **Cashless Settlement Guard:** Intercepts payments to enforce the limits of Law No. 461-VQ (15,000 AZN / 30,000 AZN monthly caps; mandatory cashless salary/tax).

#### C. `corebase_tax_az` (Azerbaijan Tax Engine)
- **Tax Rules Implementation:** Effective-dated implementations of `TaxRuleProvider` from `corebase_localization_contracts`.
- **VAT Engine:** Standard 18%, 0%, and exempt operations; calculation of deductible input VAT vs output VAT; VAT deposit account tracking.
- **Corporate Profit Tax Engine:** 20% standard rate, quarterly advance payment calculation (Article 151), deductible vs non-deductible expense tracking.
- **Simplified Tax Engine:** 2% trading/service turnover tax, catering rates, and fixed monthly tax schedules.

#### D. `corebase_einvoice_az` (e-Qaimə Electronic Invoice Subsystem)
- **Document Model Mapping:** Translates internal CoreBase invoices to official State Tax Service e-Qaimə document schemas.
- **XML Generation & XSD Validation:** Generates official XML structures; validates syntax and required fields prior to signing.
- **Signing Package Formatter:** Wraps XML into `.edoc` / `.adoc` containers compatible with AsanDoc client and national digital signature specifications.
- **Portal Import/Export Reconciliation:** Reconciles exported batch documents against acknowledged and registered invoices returned by `e-taxes.gov.az`.

#### E. `corebase_payroll_az` (Azerbaijan Payroll & Statutory Deductions)
- **Personal Income Tax (PIT):** Implements 2026 tiered non-oil/gas private sector rates (Article 101.1-1: 3% up to 2,500 AZN with 200 AZN basic exemption; 75 AZN + 10% on 2,500–8,000 AZN; 625 AZN + 14% on >8,000 AZN) and oil/gas rates (14% / 25%).
- **Social Contributions (MDSS):** Implements employee (3% / 10%) and employer (22% / 15% / 11% above 8,000 AZN) schedules.
- **Unemployment & Health Insurance:** 0.5% + 0.5% unemployment; 1% + 1% compulsory health insurance (İTS) up to 8,000 AZN (0.5% on excess).
- **Automated Payroll Journal Generation:** Posts balanced salary expense, liability, and tax withholding entries to the GL.

#### F. `corebase_government_integrations_az` (Integration Adapters)
- **CBAR FX Adapter:** Daily automated fetcher for Central Bank official exchange rates from `https://cbar.az/currencies/DD.MM.YYYY.xml`.
- **Digital Signature Gateway (ASAN İmza & SİMA):** Handles out-of-band mobile signing requests via authorized gateway protocols using mTLS and vault-stored credentials.
- **Customs Declaration Adapter:** Parses customs cargo declarations (Gömrük Bəyannaməsi) for import VAT and customs duty accounting.

---

## 3. Integration with Existing CoreBase Modules

The Accounting module integrates with existing business modules exclusively through **domain events** emitted via the transactional outbox and **published service interfaces**, strictly avoiding cross-schema SQL joins or foreign keys (Invariant INV-04).

### 3.1 Interaction Matrix

| Upstream Module | Business Trigger Event | Accounting Consumer Action | Financial Posting Result |
|---|---|---|---|
| **Sales (`corebase_sales`)** | `corebase.sales.order.fulfilled` or Invoice Generated | Creates Draft Customer Invoice; evaluates tax rules. | Dr Accounts Receivable (211)<br>Cr Sales Revenue (601)<br>Cr VAT Payable (521.1) |
| **Sales (`corebase_sales`)** | `corebase.sales.payment.received` | Matches receipt to open invoice; reconciles AR subledger. | Dr Bank / Cash (223/221)<br>Cr Accounts Receivable (211) |
| **Purchase (`corebase_purchase`)** | `corebase.purchase.order.received` or Vendor Bill Created | Creates Draft Vendor Bill; verifies PO match. | Dr Inventory / Expense (201/711)<br>Dr Input VAT (241)<br>Cr Accounts Payable (531) |
| **Purchase (`corebase_purchase`)** | `corebase.purchase.payment.disbursed` | Records disbursement; checks Cashless Law threshold. | Cr Bank / Cash (223/221)<br>Dr Accounts Payable (531) |
| **Inventory (`corebase_inventory`)** | `corebase.inventory.stock.moved` (Goods Issue for Sale) | Calculates COGS via FIFO / Weighted Average. | Dr Cost of Goods Sold (701)<br>Cr Finished Goods / Merchandise (205) |
| **Inventory (`corebase_inventory`)** | `corebase.inventory.stock.adjusted` (Loss / Scrappage) | Records inventory write-off. | Dr Inventory Loss Expense (711.x)<br>Cr Inventory (201) |
| **Business Foundation (`corebase_business_foundation`)** | Counterparty lookup (`party_id`) | Attaches financial records to stable canonical Party. | Populates customer/vendor subledger dimensions. |
| **Platform Core (`corebase_core`)** | Approvals primitive / Audit | Routes high-value postings or tax submissions through approval workflows. | Emits signed audit records to `audit_events`. |

### 3.2 Decoupled Event-Driven Posting Pipeline

To prevent business transactions from failing due to accounting validation issues, financial posting follows an asynchronous, idempotent pipeline:

```
[Sales / Purchase / Stock Event]
                │
                ▼ (Transactional Outbox)
    [Event Dispatcher Worker]
                │
                ▼ (Idempotent Consumer)
┌──────────────────────────────────────────────┐
│       Accounting Event Ingestion Engine       │
│  1. Check Event Idempotency (INV-19)         │
│  2. Resolve Legal Company & Fiscal Calendar  │
│  3. Verify Fiscal Period Status (Open/Locked)│
│  4. Resolve Chart of Accounts Rules          │
│  5. Generate Unposted Journal Entry (Draft)  │
│  6. Execute Accounting Policy Check          │
│  7. Auto-Post OR Enqueue for Human Approval  │
└──────────────────────────────────────────────┘
```

---

## 4. Fundamental Accounting Invariants & Mathematical Laws

The following invariants are implemented as hard mathematical constraints, enforced at both application code and database schema levels:

### 4.1 Invariant ACCT-INV-01: Double-Entry Equilibrium
For every posted journal entry $J$, the sum of all debit lines must equal the sum of all credit lines in both the transaction currency and the company's functional currency:

$$\sum_{i \in \text{Lines}(J)} \text{debit\_amount}_i = \sum_{i \in \text{Lines}(J)} \text{credit\_amount}_i$$

$$\sum_{i \in \text{Lines}(J)} \text{base\_debit\_amount}_i = \sum_{i \in \text{Lines}(J)} \text{base\_credit\_amount}_i$$

*Enforcement:* PostgreSQL constraint / trigger check on entry status transition from `DRAFT` to `POSTED`, plus Pydantic validation before database write.

### 4.2 Invariant ACCT-INV-02: Immutability of Posted Records (Invariant INV-18)
Once a journal entry transitions to `POSTED`, no column other than reconciliation/matching metadata may ever be modified. Rows in `accounting_entries` and `accounting_entry_lines` cannot be updated or deleted.
*Enforcement:* PostgreSQL `REVOKE UPDATE, DELETE ON TABLE accounting_entries, accounting_entry_lines FROM corebase_app;` enforced via migration script. Corrections require an explicit reversing entry.

### 4.3 Invariant ACCT-INV-03: Zero Floating-Point Arithmetic (Invariant INV-09)
All monetary amounts are stored as `NUMERIC(20,6)` in PostgreSQL and represented in Python using the `Money` value object (`minor_units: int`, `currency: CurrencyCode`, `rounding_mode: RoundingMode`). No `float` or unquantized `Decimal` may cross any service boundary.

### 4.4 Invariant ACCT-INV-04: Strict Tenant Isolation & Composite Integrity (ADR-0020)
All financial tables carry `tenant_id uuid NOT NULL`. All foreign keys between tenant-scoped entities are composite:
```sql
FOREIGN KEY (journal_id, tenant_id) REFERENCES accounting_journals(id, tenant_id)
```
Cross-tenant references are mathematically impossible at the database constraint level.

### 4.5 Invariant ACCT-INV-05: Effective-Dated Fiscal Rule Versioning (Invariant INV-22)
Tax and statutory rules are never overwritten. When tax rates change, a new rule version with an `effective_interval = [start_date, end_date)` is introduced. Every posted financial document records a `RuleSnapshot(rule_id, rule_version, payload, country_pack)` ensuring historical transactions are never recalculated under future tax rules.

---

## 5. Multi-Currency & Foreign Exchange (FX) Architecture

CoreBase supports multi-currency operations across three distinct currency concepts:

1. **Transaction Currency ($C_{\text{trx}}$):** The currency in which the invoice, payment, or expense was originally transacted (e.g., USD, EUR, TRY).
2. **Functional / Base Currency ($C_{\text{base}}$):** The primary operating currency of the legal company, determined by its country binding (for Azerbaijan, AZN). All GL accounts roll up into $C_{\text{base}}$.
3. **Presentation Currency ($C_{\text{pres}}$):** The currency in which consolidated management reports are viewed by tenant executives.

### 5.1 FX Conversion & Realized / Unrealized Gains and Losses
When an invoice is issued in USD at exchange rate $R_1$, and paid at date $T_2$ when the rate is $R_2$:
- If $R_2 > R_1$: A foreign exchange gain is realized.
- If $R_2 < R_1$: A foreign exchange loss is realized.

The posting engine automatically constructs and balances the realized FX variance entry:
- Dr Bank Account (223) @ $R_2$
- Cr Accounts Receivable (211) @ $R_1$
- Cr Foreign Exchange Gain (631.2) [or Dr Foreign Exchange Loss (731.2)] for the difference.

At period close, outstanding foreign-currency balances in monetary accounts (bank accounts, AR, AP) undergo automatic **Unrealized FX Revaluation** using the closing official CBAR exchange rate, posting reversing revaluation journals into the closing period.

---

## 6. Multi-Company & Intercompany Financial Architecture

CoreBase supports multi-company operations within a single tenant boundary (ADR-0008, §11.2):
- **Legal Entity Isolation:** Each legal company (`companies.id`) represents an autonomous fiscal entity with its own primary country pack binding, default currency, and tax registration.
- **Intercompany Accounts:** Transactions between sister companies within the same tenant require balanced intercompany clearing accounts (e.g., *Due to / Due from Sister Company*).
- **Consolidation Seam:** Consolidated reporting aggregates separate company ledgers into a single presentation currency while tracking intercompany eliminations.

---

## 7. AI Platform Contracts Integration

In strict compliance with Invariants **INV-01**, **INV-05**, **INV-12**, and **INV-17**:
- **AI is an Assistant, Never a Financial Ledger Authority:** AI models have zero write access to ledger tables and cannot bypass `PolicyService`.
- **Allowed AI Capabilities (Phase 9+ Preparation):**
  1. *Optical Character Recognition (OCR) & Invoice Data Extraction:* Translating uploaded vendor receipts into **DRAFT** vendor bills (Risk Class L2).
  2. *Expense Categorization Suggestions:* Recommending GL account codes based on historical patterns; requires human confirmation before posting.
  3. *Bank Reconciliation Matching Suggestions:* Recommending matches between statement lines and open ledger entries.
  4. *Anomaly Detection:* Alerting chief accountants to unusual transaction amounts or out-of-sequence numbering.
- **Deterministic Validation:** All AI-suggested entries pass through the exact same deterministic accounting validation engine, tax calculation rules, and maker-checker gates as human-entered drafts.

---

## 8. Summary of Architectural Deliverables & Extensibility

By maintaining strict adherence to the two-tier architecture, CoreBase Phase 8 guarantees:
1. Complete statutory compliance for Azerbaijani commercial operations.
2. Complete architectural independence of the Core from country-specific tax and legal quirks.
3. Clean, test-proven extension seams for future European and Middle Eastern country localizations.
