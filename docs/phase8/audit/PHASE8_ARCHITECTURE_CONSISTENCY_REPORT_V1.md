# COREBASE ERP — PHASE 8 ARCHITECTURE CONSISTENCY REPORT (V1)

**Audit Version:** 1.0.0  
**Audit Date:** 2026-10-17  
**Domain:** System Architecture, Domain Boundaries, Database Topology & Invariants  
**Review Board Focus:** Enterprise ERP Architecture, Python/FastAPI/SQLAlchemy Engineering, PostgreSQL Multi-Tenancy

---

## 1. Executive Summary

CoreBase ERP is engineered as a clean-architecture, Python-first modular enterprise system. Phase 8 introduces both the **Core Accounting Subsystem** and the **Regulatory Intelligence Subsystem**. A successful enterprise financial engine demands strict decoupling between core general ledger mechanics, country-specific statutory localizations, and external compliance intelligence services.

This report audits the architectural consistency across all 22 Phase 8 specification documents and ADR-0026, resolving interface mismatches, schema ambiguities, and transaction boundary contracts.

---

## 2. Multi-Tier Module & Package Architecture

The review board audited the package structure across the four architectural tiers to ensure zero circular dependencies and enforce strict layer encapsulation:

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│ TIER 4: REGULATORY INTELLIGENCE (corebase_regulatory_intelligence)               │
│ - Source Adapters (A, B, C)       - Local LLM Legal Impact Analysis             │
│ - SHA-256 & AST Change Detection  - EffectiveDatedRule Compilation & Packaging  │
└───────────────────────────────────────┬─────────────────────────────────────────┘
                                        │ Compiles & signs update packages (.rup)
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ TIER 3: COUNTRY LOCALIZATION PACK (corebase_localization_az)                    │
│ - Azerbaijani Statutory CoA (MHMQ) - e-Qaimə XML Serialization & XSD Validation │
│ - Tax Code 101.1-1 Payroll Engine  - VAT Deposit Clearing Rules (Art 175)       │
└───────────────────────────────────────┬─────────────────────────────────────────┘
                                        │ Implements localization ports & rules
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ TIER 2: ACCOUNTING CORE (corebase_accounting_core)                              │
│ - General Ledger & CoA Engine      - Immutable Journal Posting (INV-01..INV-05) │
│ - Accounts Receivable & Payable    - Multi-Currency & FX Gain/Loss Mechanics    │
│ - Fiscal Periods & Period Closing  - Transactional Outbox & Event Publishing    │
└───────────────────────────────────────┬─────────────────────────────────────────┘
                                        │ Depends strictly on base enterprise kernel
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ TIER 1: PLATFORM CORE & FOUNDATION KERNEL                                       │
│ - corebase_contracts (Money, Decimals) - corebase_identity (RBAC, Sessions)     │
│ - corebase_organization (Tenants, Co)  - corebase_audit (Tamper-evident logs)   │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 2.1 Package Decoupling Invariants
1. **Zero Localization Leakage in Core:** `corebase_accounting_core` must never import from `corebase_localization_az` or `corebase_regulatory_intelligence`. Core accounting deals strictly with debit, credit, accounts, journals, currencies, and immutable balances.
2. **Pluggable Localization Ports:** Country-specific rules (such as Azerbaijani 3-tier PIT or VAT deposit clearing) plug into `corebase_accounting_core` via well-defined extension points (`TaxCalculationPort`, `InvoiceExportPort`).
3. **Decoupled Regulatory Intelligence:** Regulatory Intelligence is a standalone service hub. A failure or delay in regulatory web monitoring or local LLM parsing has zero operational impact on active accounting posting.

---

## 3. Database Schema Topology & Multi-Tenancy Architecture

### 3.1 Schema Namespace Separation (Reconciliation of Finding F-ARC-02)
The Phase 8 specification suite initially left ambiguous how PostgreSQL schemas should be structured between tenant data and regulatory definitions. The review board establishes the following canonical topology:

| Database Schema | Scope | Multi-Tenancy Mechanism | Primary Entities |
|---|---|---|---|
| **`public`** (Operational ERP) | Tenant-Specific Operational Data | PostgreSQL Row-Level Security (RLS) via `app.current_tenant_id` | `chart_of_accounts`, `fiscal_years`, `fiscal_periods`, `journals`, `journal_entries`, `journal_entry_lines`, `invoices`, `invoice_lines`, `bills`, `bill_lines`, `payments`, `bank_accounts`, `tenant_rule_activations` |
| **`corebase_regulatory`** (System Catalog) | Global Statutory Compliance Catalog | Read-only to tenant workers; managed by Compliance Maintenance Node | `regulatory_sources`, `regulatory_documents`, `regulatory_document_revisions`, `regulatory_rules`, `regulatory_update_packages` |

### 3.2 Tenant Isolation & Composite Key Invariants
To prevent cross-tenant data corruption and enforce strict company-level ledger segregation, every financial table in the operational schema must enforce composite keys:

```sql
-- Canonical Composite Foreign Key Invariant on all Accounting Entities
CONSTRAINT fk_journal_entry_company FOREIGN KEY (tenant_id, company_id)
    REFERENCES companies (tenant_id, id) ON DELETE RESTRICT;

CONSTRAINT fk_journal_entry_period FOREIGN KEY (tenant_id, fiscal_period_id)
    REFERENCES fiscal_periods (tenant_id, id) ON DELETE RESTRICT;

CONSTRAINT fk_line_entry FOREIGN KEY (tenant_id, journal_entry_id)
    REFERENCES journal_entries (tenant_id, id) ON DELETE CASCADE;

CONSTRAINT fk_line_account FOREIGN KEY (tenant_id, account_id)
    REFERENCES chart_of_accounts (tenant_id, id) ON DELETE RESTRICT;
```

### 3.3 Tenant Rule Activations
`tenant_rule_activations` bridges the system regulatory catalog and customer tenants:
- Stores `(tenant_id, company_id, rule_id, activated_at, activated_by, status)`.
- Governed by RLS: tenants can only inspect and toggle rule activations within their own organization.

---

## 4. Financial Invariants & Ledger Immutability

The review board verified the mathematical and transactional invariants across Phase 8 specifications:

### 4.1 Invariant Table (INV-01 through INV-22)

| Invariant ID | Name | Architectural Enforcement | Severity |
|---|---|---|---|
| **INV-01** | Double-Entry Balancing | `CHECK (debit_total = credit_total)` and line-level aggregate validation before status transition to `POSTED`. | BLOCKER |
| **INV-02** | Exact Decimal Arithmetic | Prohibit floating-point types (`REAL`, `FLOAT`, `DOUBLE PRECISION`). Monetary amounts stored as `NUMERIC(20, 6)`; rates stored as `NUMERIC(14, 4)` or `NUMERIC(8, 6)`. | BLOCKER |
| **INV-03** | Posted Ledger Immutability | Database trigger and SQLAlchemy event listeners reject `UPDATE` or `DELETE` on rows where `status = 'POSTED'`. | BLOCKER |
| **INV-04** | Compensating Reversals | Corrections to posted journals execute strictly via reversing journal entries (`is_reversal = true`, `reversing_entry_id` foreign key). | HIGH |
| **INV-05** | Fiscal Period Closure Lock | Postings to a fiscal period where `is_closed = true` are rejected at API and database constraint levels. | BLOCKER |
| **INV-06** | Currency Consistency | Multi-currency transactions record transaction currency amount, functional currency amount, exchange rate, and rate source timestamp. | HIGH |
| **INV-07** | Foreign Exchange Gain/Loss | Revaluation and invoice-payment settlements calculate realized/unrealized FX differences and generate automatic balancing journal entries. | HIGH |
| **INV-08** | Idempotent Posting | Every posting request requires a unique `idempotency_key` (UUID); duplicates return cached response without double-posting. | HIGH |
| **INV-09** | Dual Authorization (SoD) | Maker-checker enforcement: `created_by_user_id != posted_by_user_id` on journals exceeding organization threshold. | MEDIUM |
| **INV-18** | Effective-Dated Rule Isolation | Ledger transactions bind to the exact statutory rule version active on `entry_date`, immune to subsequent rule changes. | BLOCKER |
| **INV-20** | Cryptographic Update Signing | Regulatory update packages must verify against Ed25519 Root Public Key before local staging. | HIGH |
| **INV-22** | Historical Reproducibility | Financial reports generated for historical dates must produce identical numbers across time. | HIGH |

---

## 5. Domain Events & Transactional Outbox Architecture

All financial state transitions publish typed domain events via a Transactional Outbox table (`accounting_outbox_events`), guaranteeing atomicity between ledger state and message publishing:

```sql
CREATE TABLE public.accounting_outbox_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    company_id UUID NOT NULL,
    event_type VARCHAR(128) NOT NULL,
    event_payload JSONB NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL UNIQUE,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    published_at TIMESTAMPTZ,
    status VARCHAR(32) NOT NULL DEFAULT 'PENDING'
);
```

### 5.1 Event Catalog
- `accounting.chart_of_accounts.created`
- `accounting.journal_entry.posted`
- `accounting.journal_entry.reversed`
- `accounting.fiscal_period.closed`
- `accounting.invoice.issued`
- `accounting.invoice.paid`
- `accounting.e_qaime.exported`
- `accounting.regulatory_rule.activated`

---

## 6. API Contracts, RFC 7807 & Typographical Corrections

### 6.1 Resolution of Corrupted Class Names (Finding F-ARC-01)
In `docs/phase8/PHASE8_API_AND_EVENTS_V1.md` §3.2, lines 108 and 116 contained corrupted multi-byte characters (`E置いてRegistrationAck` and `E置いてExportResponse`). These were corrected to:
- `EQaimeRegistrationAck`
- `EQaimeExportResponse`

### 6.2 Error Taxonomy (RFC 7807 Problem Details)
The accounting API standardizes all operational errors using RFC 7807 schemas:
- `ERR_ACCOUNTING_UNBALANCED_ENTRY`: Journal debits and credits do not balance.
- `ERR_ACCOUNTING_PERIOD_CLOSED`: Posting attempted into a closed fiscal period.
- `ERR_ACCOUNTING_LOCKED_LEDGER`: Modification attempted on immutable posted transaction.
- `ERR_ACCOUNTING_EXCHANGE_RATE_MISSING`: FX rate unavailable for transaction currency and date.
- `ERR_ACCOUNTING_INSUFFICIENT_FUNDS`: Payment exceeds available account balance.
- `ERR_REGULATORY_SIGNATURE_INVALID`: Update package failed Ed25519 verification.

---

## 7. Decoupling Assessment: Accounting Core vs. Regulatory Intelligence

A vital finding of this architectural review is the formal decoupling of **Phase 8.1 Accounting Core** from **Regulatory Intelligence Stages R1–R6**:
1. **Core Accounting Independence:** The double-entry general ledger, chart of accounts, journal posting engine, accounts payable/receivable, and fiscal period closing engine require **zero** external regulatory web crawlers or local LLM pipelines.
2. **Implementation Sequence:** Phase 8.1 implementation can and should begin immediately. The regulatory intelligence subsystem serves as an external feeder of rule parameter changes; its implementation proceeds in parallel without blocking foundational ledger delivery.
