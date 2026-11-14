# Phase 8 — Financial Data Model & Relational Architecture V1

**Document Identifier:** `COREBASE-DATA-PHASE8-006`  
**Status:** PROPOSED — DATABASE ARCHITECTURE SPECIFICATION  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Governing ADRs:** ADR-0003 (RLS Tenancy), ADR-0017 (SQLAlchemy 2.x/Postgres), ADR-0020 (Composite Tenant Foreign Keys)  
**Schema Namespace:** `public` (shared schema with RLS isolation)  

---

## 1. Relational Architecture Principles

In strict alignment with CoreBase platform architecture:
1. **Multi-Tenancy via PostgreSQL RLS (ADR-0003 & Invariant INV-03):** Every tenant-scoped financial table contains `tenant_id uuid NOT NULL`. Row-Level Security is enabled and **forced** (`FORCE ROW LEVEL SECURITY`). The database runtime role (`corebase_app`) does not hold `BYPASSRLS`.
2. **Structural Relational Integrity (ADR-0020):** Every foreign key between tenant-owned entities is composite: `FOREIGN KEY (child.parent_id, child.tenant_id) REFERENCES parent(id, tenant_id)`. Cross-tenant data linkages are structurally impossible at the constraint level.
3. **Monetary Precision Model (Invariant INV-09):** All financial amounts are stored as `NUMERIC(20,6)` in PostgreSQL. Exchange rates are stored as `NUMERIC(18,8)`.
4. **Append-Only Immutability for Posted Ledgers (Invariant INV-18):** `UPDATE` and `DELETE` privileges on `accounting_entries` and `accounting_entry_lines` are revoked from the application role. Corrections require new reversing entries.
5. **No Cross-Module Schema Couplings (Invariant INV-04):** Accounting does not create foreign keys into private tables of `corebase_sales`, `corebase_purchase`, or `corebase_inventory`. External references are stored as UUIDs (`source_document_id`, `source_document_type`). References to counterparties point exclusively to the canonical Party model in `corebase_business_foundation` (`party_id`).

---

## 2. Complete Entity Catalogue

The Phase 8 database schema introduces 16 core entities:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           CORE FINANCIAL LEDGER                             │
│  - accounting_fiscal_years          - accounting_fiscal_periods             │
│  - accounting_journals              - accounting_accounts                   │
│  - accounting_entries (Append-Only) - accounting_entry_lines (Append-Only)  │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
┌──────────────────────────────────────┴──────────────────────────────────────┐
│                        SUBLEDGERS & OPERATIONAL MODELS                      │
│  - accounting_invoices (AR/AP)      - accounting_invoice_lines              │
│  - accounting_payments              - accounting_reconciliations            │
│  - accounting_bank_accounts         - accounting_bank_statements            │
│  - accounting_fixed_assets          - accounting_depreciation_schedules     │
│  - accounting_inventory_valuations  - accounting_tax_snapshots              │
│  - accounting_eqaime_documents      - accounting_idempotency_records        │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Relational Table Specifications (DDL Patterns)

### 3.1 Fiscal Years & Accounting Periods

```sql
-- Fiscal Years
CREATE TABLE accounting_fiscal_years (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    company_id UUID NOT NULL,
    year_name VARCHAR(64) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    is_closed BOOLEAN NOT NULL DEFAULT FALSE,
    closed_at TIMESTAMPTZ,
    closed_by_user_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_fiscal_years_id_tenant UNIQUE (id, tenant_id),
    CONSTRAINT uq_fiscal_years_company_dates UNIQUE (company_id, tenant_id, start_date, end_date),
    CONSTRAINT fk_fiscal_years_company FOREIGN KEY (company_id, tenant_id) REFERENCES companies(id, tenant_id),
    CONSTRAINT chk_fiscal_year_dates CHECK (start_date < end_date)
);
ALTER TABLE accounting_fiscal_years ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_fiscal_years FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_fiscal_years ON accounting_fiscal_years
    USING (tenant_id = current_setting('corebase.tenant_id', true)::uuid);

-- Fiscal Periods (e.g. Monthly / Quarterly)
CREATE TABLE accounting_fiscal_periods (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    fiscal_year_id UUID NOT NULL,
    period_number INT NOT NULL,
    period_name VARCHAR(64) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'OPEN', -- OPEN, SOFT_LOCKED, HARD_LOCKED
    locked_at TIMESTAMPTZ,
    locked_by_user_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_fiscal_periods_id_tenant UNIQUE (id, tenant_id),
    CONSTRAINT uq_fiscal_periods_year_num UNIQUE (fiscal_year_id, tenant_id, period_number),
    CONSTRAINT fk_fiscal_periods_year FOREIGN KEY (fiscal_year_id, tenant_id) REFERENCES accounting_fiscal_years(id, tenant_id),
    CONSTRAINT chk_period_dates CHECK (start_date <= end_date),
    CONSTRAINT chk_period_status CHECK (status IN ('OPEN', 'SOFT_LOCKED', 'HARD_LOCKED'))
);
ALTER TABLE accounting_fiscal_periods ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_fiscal_periods FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_fiscal_periods ON accounting_fiscal_periods
    USING (tenant_id = current_setting('corebase.tenant_id', true)::uuid);
```

### 3.2 Chart of Accounts & Journals

```sql
-- Chart of Accounts
CREATE TABLE accounting_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    company_id UUID NOT NULL,
    account_code VARCHAR(32) NOT NULL,
    account_name VARCHAR(255) NOT NULL,
    account_class INT NOT NULL, -- 1=Non-current Assets, 2=Current Assets, 3=Equity, 4=Long-term Liab, 5=Short-term Liab, 6=Revenue, 7=Expense, 8=Extraordinary, 9=Off-balance
    account_type VARCHAR(64) NOT NULL, -- ASSET, LIABILITY, EQUITY, REVENUE, EXPENSE
    normal_balance VARCHAR(16) NOT NULL, -- DEBIT, CREDIT
    parent_account_id UUID,
    currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
    is_reconciliation BOOLEAN NOT NULL DEFAULT FALSE, -- Control account for AR/AP
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_accounts_id_tenant UNIQUE (id, tenant_id),
    CONSTRAINT uq_accounts_code_company UNIQUE (company_id, tenant_id, account_code),
    CONSTRAINT fk_accounts_company FOREIGN KEY (company_id, tenant_id) REFERENCES companies(id, tenant_id),
    CONSTRAINT fk_accounts_parent FOREIGN KEY (parent_account_id, tenant_id) REFERENCES accounting_accounts(id, tenant_id),
    CONSTRAINT chk_account_normal_balance CHECK (normal_balance IN ('DEBIT', 'CREDIT')),
    CONSTRAINT chk_account_class CHECK (account_class BETWEEN 1 AND 9)
);
ALTER TABLE accounting_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_accounts FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_accounts ON accounting_accounts
    USING (tenant_id = current_setting('corebase.tenant_id', true)::uuid);

-- Accounting Journals
CREATE TABLE accounting_journals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    company_id UUID NOT NULL,
    journal_code VARCHAR(16) NOT NULL,
    journal_name VARCHAR(128) NOT NULL,
    journal_type VARCHAR(32) NOT NULL, -- GENERAL, SALES, PURCHASE, BANK, CASH, PAYROLL, ADJUSTMENT
    default_debit_account_id UUID,
    default_credit_account_id UUID,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_journals_id_tenant UNIQUE (id, tenant_id),
    CONSTRAINT uq_journals_code_company UNIQUE (company_id, tenant_id, journal_code),
    CONSTRAINT fk_journals_company FOREIGN KEY (company_id, tenant_id) REFERENCES companies(id, tenant_id),
    CONSTRAINT fk_journals_def_debit FOREIGN KEY (default_debit_account_id, tenant_id) REFERENCES accounting_accounts(id, tenant_id),
    CONSTRAINT fk_journals_def_credit FOREIGN KEY (default_credit_account_id, tenant_id) REFERENCES accounting_accounts(id, tenant_id)
);
ALTER TABLE accounting_journals ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_journals FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_journals ON accounting_journals
    USING (tenant_id = current_setting('corebase.tenant_id', true)::uuid);
```

### 3.3 General Ledger: Journal Entries & Lines (Append-Only)

```sql
-- Journal Entries (Header)
CREATE TABLE accounting_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    company_id UUID NOT NULL,
    journal_id UUID NOT NULL,
    period_id UUID NOT NULL,
    entry_number VARCHAR(64) NOT NULL,
    entry_date DATE NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'DRAFT', -- DRAFT, PENDING_APPROVAL, POSTED, REVERSED
    source_document_type VARCHAR(64), -- e.g. SALES_INVOICE, VENDOR_BILL, PAYMENT, PAYROLL
    source_document_id UUID,
    reversal_of_entry_id UUID,
    rule_snapshot_id UUID,
    memo TEXT,
    created_by_user_id UUID NOT NULL,
    approved_by_user_id UUID,
    posted_at TIMESTAMPTZ,
    posted_by_user_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_entries_id_tenant UNIQUE (id, tenant_id),
    CONSTRAINT uq_entries_num_company UNIQUE (company_id, tenant_id, entry_number),
    CONSTRAINT fk_entries_company FOREIGN KEY (company_id, tenant_id) REFERENCES companies(id, tenant_id),
    CONSTRAINT fk_entries_journal FOREIGN KEY (journal_id, tenant_id) REFERENCES accounting_journals(id, tenant_id),
    CONSTRAINT fk_entries_period FOREIGN KEY (period_id, tenant_id) REFERENCES accounting_fiscal_periods(id, tenant_id),
    CONSTRAINT fk_entries_reversal FOREIGN KEY (reversal_of_entry_id, tenant_id) REFERENCES accounting_entries(id, tenant_id),
    CONSTRAINT chk_entry_status CHECK (status IN ('DRAFT', 'PENDING_APPROVAL', 'POSTED', 'REVERSED'))
);
ALTER TABLE accounting_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_entries FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_entries ON accounting_entries
    USING (tenant_id = current_setting('corebase.tenant_id', true)::uuid);

-- Journal Entry Lines
CREATE TABLE accounting_entry_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    entry_id UUID NOT NULL,
    account_id UUID NOT NULL,
    party_id UUID, -- References corebase_business_foundation party
    line_number INT NOT NULL,
    currency VARCHAR(3) NOT NULL,
    amount_currency NUMERIC(20,6) NOT NULL, -- In transaction currency
    fx_rate NUMERIC(18,8) NOT NULL DEFAULT 1.00000000,
    debit_amount NUMERIC(20,6) NOT NULL DEFAULT 0.000000, -- In base currency (AZN)
    credit_amount NUMERIC(20,6) NOT NULL DEFAULT 0.000000, -- In base currency (AZN)
    cost_center VARCHAR(64),
    project_code VARCHAR(64),
    branch_id UUID,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_entry_lines_id_tenant UNIQUE (id, tenant_id),
    CONSTRAINT uq_entry_lines_entry_line UNIQUE (entry_id, tenant_id, line_number),
    CONSTRAINT fk_entry_lines_entry FOREIGN KEY (entry_id, tenant_id) REFERENCES accounting_entries(id, tenant_id) ON DELETE CASCADE,
    CONSTRAINT fk_entry_lines_account FOREIGN KEY (account_id, tenant_id) REFERENCES accounting_accounts(id, tenant_id),
    CONSTRAINT chk_line_amounts CHECK (debit_amount >= 0 AND credit_amount >= 0),
    CONSTRAINT chk_line_one_sided CHECK ((debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0))
);
ALTER TABLE accounting_entry_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_entry_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_entry_lines ON accounting_entry_lines
    USING (tenant_id = current_setting('corebase.tenant_id', true)::uuid);
```

### 3.4 Invoicing & Subledgers (AR / AP)

```sql
-- Accounting Invoices (Customer Invoices & Vendor Bills)
CREATE TABLE accounting_invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    company_id UUID NOT NULL,
    party_id UUID NOT NULL, -- Customer or Vendor from Business Foundation
    invoice_number VARCHAR(64) NOT NULL,
    invoice_type VARCHAR(32) NOT NULL, -- CUSTOMER_INVOICE, VENDOR_BILL, CUSTOMER_CREDIT_NOTE, VENDOR_CREDIT_NOTE
    issue_date DATE NOT NULL,
    due_date DATE NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
    fx_rate NUMERIC(18,8) NOT NULL DEFAULT 1.00000000,
    base_amount NUMERIC(20,6) NOT NULL DEFAULT 0.000000,
    vat_amount NUMERIC(20,6) NOT NULL DEFAULT 0.000000,
    total_amount NUMERIC(20,6) NOT NULL DEFAULT 0.000000,
    residual_amount NUMERIC(20,6) NOT NULL, -- Unpaid open balance
    status VARCHAR(32) NOT NULL DEFAULT 'DRAFT', -- DRAFT, APPROVED, POSTED, PAID, PARTIALLY_PAID, CANCELLED
    journal_entry_id UUID, -- Linked posted GL entry
    rule_snapshot_id UUID, -- Invariant INV-22
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_invoices_id_tenant UNIQUE (id, tenant_id),
    CONSTRAINT uq_invoices_num_company UNIQUE (company_id, tenant_id, invoice_type, invoice_number),
    CONSTRAINT fk_invoices_company FOREIGN KEY (company_id, tenant_id) REFERENCES companies(id, tenant_id),
    CONSTRAINT fk_invoices_entry FOREIGN KEY (journal_entry_id, tenant_id) REFERENCES accounting_entries(id, tenant_id),
    CONSTRAINT chk_invoice_type CHECK (invoice_type IN ('CUSTOMER_INVOICE', 'VENDOR_BILL', 'CUSTOMER_CREDIT_NOTE', 'VENDOR_CREDIT_NOTE')),
    CONSTRAINT chk_invoice_status CHECK (status IN ('DRAFT', 'APPROVED', 'POSTED', 'PAID', 'PARTIALLY_PAID', 'CANCELLED'))
);
ALTER TABLE accounting_invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_invoices FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_invoices ON accounting_invoices
    USING (tenant_id = current_setting('corebase.tenant_id', true)::uuid);
```

### 3.5 Electronic Invoice (e-Qaimə) Data Model

```sql
-- e-Qaimə Records
CREATE TABLE accounting_eqaime_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    company_id UUID NOT NULL,
    invoice_id UUID NOT NULL,
    document_type VARCHAR(16) NOT NULL, -- EQ-01 to EQ-09
    document_uuid UUID NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
    xml_payload TEXT NOT NULL,
    sha256_hash VARCHAR(64) NOT NULL,
    signature_container_path VARCHAR(255),
    signed_by_user_id UUID,
    signed_at TIMESTAMPTZ,
    serie VARCHAR(16), -- Official STS Serie e.g. 'AA'
    number VARCHAR(32), -- Official STS Number e.g. '1234567'
    registration_date TIMESTAMPTZ,
    sts_response_code VARCHAR(32),
    sts_response_message TEXT,
    buyer_accepted_at TIMESTAMPTZ,
    buyer_rejected_at TIMESTAMPTZ,
    buyer_rejection_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_eqaime_id_tenant UNIQUE (id, tenant_id),
    CONSTRAINT uq_eqaime_invoice UNIQUE (invoice_id, tenant_id),
    CONSTRAINT fk_eqaime_invoice FOREIGN KEY (invoice_id, tenant_id) REFERENCES accounting_invoices(id, tenant_id) ON DELETE RESTRICT,
    CONSTRAINT chk_eqaime_status CHECK (status IN ('DRAFT', 'VALIDATED', 'PENDING_APPROVAL', 'APPROVED', 'PENDING_SIGNATURE', 'SIGNED', 'EXPORTED', 'SUBMITTED', 'REGISTERED', 'ACCEPTED', 'BUYER_REJECTED', 'CANCELLED'))
);
ALTER TABLE accounting_eqaime_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounting_eqaime_documents FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_eqaime ON accounting_eqaime_documents
    USING (tenant_id = current_setting('corebase.tenant_id', true)::uuid);
```

---

## 4. Key Performance Indexes & Table Partitioning

### 4.1 Indexing Strategy
To guarantee fast subledger reporting and trial balance queries:
```sql
CREATE INDEX idx_entry_lines_account_period ON accounting_entry_lines(tenant_id, account_id, created_at);
CREATE INDEX idx_entry_lines_party ON accounting_entry_lines(tenant_id, party_id) WHERE party_id IS NOT NULL;
CREATE INDEX idx_entries_company_date ON accounting_entries(tenant_id, company_id, entry_date);
CREATE INDEX idx_invoices_party_residual ON accounting_invoices(tenant_id, party_id, residual_amount) WHERE residual_amount > 0;
CREATE INDEX idx_eqaime_serie_number ON accounting_eqaime_documents(tenant_id, serie, number);
```

### 4.2 Monthly Partitioning Strategy (Growth Seam)
Under high transaction volumes, `accounting_entries` and `accounting_entry_lines` are architected to be partitioned by `entry_date` (monthly ranges) without changing query semantics, preserving zero-downtime scaling per ARCHITECTURE.md §26.3.
