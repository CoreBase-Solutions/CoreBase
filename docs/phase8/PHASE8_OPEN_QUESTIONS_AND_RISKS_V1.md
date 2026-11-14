# Phase 8 — Open Questions, Regulatory Risks & Verification Backlog V1

**Document Identifier:** `COREBASE-RISK-PHASE8-012`  
**Status:** PROPOSED — RISK LOG & SPECIALIST BACKLOG  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Governing Rule:** CoreBase Architectural Integrity — Unresolved legal or architectural risks must be explicitly catalogued, never hidden.  

---

## 1. Executive Risk Assessment

Deploying accounting and statutory financial software in the Republic of Azerbaijan involves strict regulatory liability. Under Azerbaijani law, corporate accounting errors, underpayment of taxes, or non-compliant invoicing expose businesses and company directors to severe financial sanctions (Tax Code Article 58) and potential administrative or criminal liability.

CoreBase maintains a policy of **uncompromising transparency**:
- Functionality is never claimed as legally compliant without written specialist validation.
- Government API availability is never assumed without an executed integration contract.
- All unresolved architectural and regulatory decisions are tracked in this register.

---

## 2. Regulatory & Legal Risk Register

| Risk ID | Risk Title & Description | Severity | Likelihood | Impact on CoreBase | Concrete Architectural Mitigation |
|---|---|---|---|---|---|
| **RISK-01** | **Absence of Public STS e-Qaimə API**<br>The State Tax Service does not provide an open public REST API for invoice submission. | **High** | Certain (100%) | Marketing CoreBase as "1-click automatic cloud submission without user involvement" would be false and legally risky. | Architect a dual-mode engine: (1) Production-ready official batch XML export and AsanDoc signing container creation; (2) Pre-built adapter seam ready for accredited bilateral STS onboarding. |
| **RISK-02** | **2026 Payroll Reform Administrative Circulars**<br>The 2026 income tax reform (Art. 101.1-1) introduces 3% / 10% / 14% tiers. Subordinate circulars regarding primary workplace proof and personal allowances (Art. 102) may undergo administrative refinement. | **Medium** | Medium | Potential variance in edge-case salary deductions (e.g. cumulative monthly bonuses vs. standard salaries). | Implement payroll rules behind versioned, effective-dated rule providers (`corebase_localization_contracts`). Parameterize deduction rules in database-driven rule sets. |
| **RISK-03** | **Cashless Settlements Law Violation Penalties**<br>Violating the 15,000 / 30,000 AZN monthly cash ceiling triggers penalties of 10% (first), 20% (second), and 40% (third+) of the transaction amount. | **High** | Medium | A software flaw allowing cash disbursement beyond quota exposes the customer to direct state fines. | Implement hard server-side policy validators in `corebase_accounting_az` that block cash transactions exceeding cumulative monthly limits. |
| **RISK-04** | **Foreign Exchange Revaluation Timing Discrepancy**<br>CBAR publishes official exchange rates at ~16:00 AZT, taking effect for the subsequent day. Transactions executed during the day before publication must apply the published rate of that date. | **Low** | Low | Minor accounting variance in foreign currency settlements. | CBAR FX worker logs exact effective dates and maintains an explicit date-to-rate lookup index, logging source XML metadata. |
| **RISK-05** | **Input VAT Creditability Loss on Split Payments**<br>If a user pays a vendor's base invoice but fails to pay the VAT amount to the vendor's Treasury VAT sub-account, input VAT cannot be credited. | **High** | Medium | Financial loss to customer (loss of 18% tax credit). | The payment disbursement workflow automatically splits VAT-registered vendor bills into two distinct payment obligations and warns if VAT is directed to a standard commercial IBAN. |

---

## 3. Technical & Architectural Risk Register

| Risk ID | Risk Title & Description | Severity | Likelihood | Impact on CoreBase | Concrete Architectural Mitigation |
|---|---|---|---|---|---|
| **TECH-01** | **General Ledger Performance Degradation at Scale**<br>Ledgers tracking millions of individual journal lines may experience slow Trial Balance and Balance Sheet generation. | **Medium** | Medium | Slow reporting queries under high tenant transaction volumes. | Schema is designed for monthly table partitioning on `entry_date`; composite indexes on `(tenant_id, account_id, created_at)` are pre-established; read models for reporting. |
| **TECH-02** | **Dual-Write Inconsistency Between Modules**<br>A sales order fulfilled in `corebase_sales` could theoretically fail to post an accounting entry in `corebase_accounting` if an unhandled network error occurs. | **Critical** | Low | Orphaned inventory or sales records with no corresponding financial entry. | Strictly prohibited by architecture: all cross-module transitions use the transactional outbox (`corebase_core.events`) with idempotent consumer guarantees (Invariant INV-19). |
| **TECH-03** | **Accidental Destructive Mutation of Posted Ledgers**<br>A future developer writing application code might attempt an `UPDATE` on a posted journal line. | **Critical** | Low | Silent corruption of financial audit trail; loss of accounting balance. | Revoke `UPDATE` and `DELETE` on posted ledger tables directly in PostgreSQL from the `corebase_app` database role (Invariant INV-18). |

---

## 4. Specialist Validation Backlog (Release-Blocking)

The following items constitute the mandatory verification backlog that must be validated in writing by licensed professionals prior to general availability:

| Item ID | Specialist Domain | Validation Task | Status |
|---|---|---|---|
| **VAL-01** | **Certified Tax Attorney** | Review and sign off on `corebase_tax_az` implementation of Tax Code Articles 101.1-1 (2026 PIT), 102.1.6 (basic monthly exemption), and 175 (VAT deposit rules). | PENDING EXTERNAL RETAINER |
| **VAL-02** | **Chief Accountant (DipIFR / CAP)** | Validate the 9-class Single Chart of Accounts (*VHP*) template and standard double-entry journal postings for all sales, purchases, stock movements, and payroll events. | PENDING EXTERNAL RETAINER |
| **VAL-03** | **Information Security Auditor** | Review ASAN İmza and SİMA digital signature workflows, mTLS certificate handling, and HashiCorp Vault credential isolation against ISO 27001 / SOC 2 requirements. | PENDING SECURITY SPRINT |
| **VAL-04** | **BTP / e-Taxes Filing Specialist** | Inspect test XML outputs of e-Qaimə documents (`EQ-01` to `EQ-09`) in the official State Tax Service test environment (*Sınaq mühiti*) to verify zero schema rejections. | PENDING ENVIRONMENT ACCESS |

---

## 5. Architectural Decision Records (ADRs) to be Authored for Phase 8

Upon formal acceptance of this specification suite, the following ADRs will be drafted and submitted to `docs/adr/`:

1. `ADR-0023 — Double-Entry General Ledger Core & Append-Only Posting Engine`: Formalizes the mathematical debit/credit invariants and DB-level `UPDATE`/`DELETE` revocation.
2. `ADR-0024 — Azerbaijan Statutory Accounting, Tax & e-Qaimə Localization Architecture`: Establishes the separation between `corebase_accounting` and `corebase_accounting_az` / `corebase_einvoice_az`.
3. `ADR-0025 — Financial Maker-Checker Controls & Cryptographic Audit Integrity`: Defines the authorization boundaries, SoD rules, and hash chaining for financial state changes.
