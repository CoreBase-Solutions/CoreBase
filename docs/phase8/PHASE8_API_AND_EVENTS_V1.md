# Phase 8 — API Contracts & Domain Events Specification V1

**Document Identifier:** `COREBASE-API-PHASE8-007`  
**Status:** PROPOSED — REST API & EVENT ARCHITECTURE  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Framework:** FastAPI / Pydantic v2 (`extra="forbid"`) / RFC 7807 `application/problem+json`  
**Prefix:** `/api/v1/accounting`  

---

## 1. REST API Design Standards & Architectural Rules

All Phase 8 endpoints strictly adhere to platform standards:
1. **Tenant & Company Context:** Resolved server-side from authenticated session cookie (`corebase_session`) and verified via `corebase_resolve_session` GUC. The client cannot forge `tenant_id`.
2. **Explicit RBAC & Policy Verification (Invariant INV-15):** Every endpoint is protected by explicit permissions (e.g., `corebase.accounting.entries.post`, `corebase.accounting.eqaime.sign`). UI visibility does not substitute for server authorization.
3. **Maker-Checker Segregation:** An actor cannot approve or post a financial document that they themselves created (`created_by_user_id != approved_by_user_id`).
4. **Idempotency Headers:** Mutating endpoints require the `Idempotency-Key: <UUID>` HTTP header to prevent duplicate financial transactions under network retries.
5. **Standard Error Responses (RFC 7807):** Failures return structured problem details with machine-readable error codes.

---

## 2. Comprehensive Endpoint Catalogue

| HTTP Method | Route Path | Required Permission | Description / Purpose |
|---|---|---|---|
| `GET` | `/api/v1/accounting/accounts` | `corebase.accounting.accounts.read` | List Chart of Accounts hierarchy with current balances. |
| `POST` | `/api/v1/accounting/accounts` | `corebase.accounting.accounts.manage` | Create a new general ledger account. |
| `GET` | `/api/v1/accounting/fiscal-periods` | `corebase.accounting.periods.read` | List fiscal years and periods with lock status. |
| `POST` | `/api/v1/accounting/fiscal-periods/{id}/lock` | `corebase.accounting.periods.manage` | Soft-lock or hard-lock a financial period. |
| `GET` | `/api/v1/accounting/entries` | `corebase.accounting.entries.read` | Search and filter journal entries (draft and posted). |
| `POST` | `/api/v1/accounting/entries` | `corebase.accounting.entries.create` | Create an unposted journal entry (draft). |
| `POST` | `/api/v1/accounting/entries/{id}/post` | `corebase.accounting.entries.post` | **Post Journal Entry:** Validates balance, period lock, and maker-checker; makes record immutable. |
| `POST` | `/api/v1/accounting/entries/{id}/reverse` | `corebase.accounting.entries.reverse` | Create and post a balanced reversing entry. |
| `GET` | `/api/v1/accounting/invoices` | `corebase.accounting.invoices.read` | List customer invoices and vendor bills with residual amounts. |
| `POST` | `/api/v1/accounting/invoices` | `corebase.accounting.invoices.create` | Create a customer invoice or vendor bill draft. |
| `POST` | `/api/v1/accounting/invoices/{id}/post` | `corebase.accounting.invoices.post` | Post invoice, generate GL entry, and instantiate e-Qaimə draft. |
| `GET` | `/api/v1/accounting/eqaime` | `corebase.accounting.eqaime.read` | List e-Qaimə electronic invoices with status and series. |
| `POST` | `/api/v1/accounting/eqaime/{id}/validate` | `corebase.accounting.eqaime.manage` | Validate e-Qaimə against official STS XML XSD schema. |
| `POST` | `/api/v1/accounting/eqaime/{id}/export-xml` | `corebase.accounting.eqaime.manage` | Generate and export signed XML batch package. |
| `POST` | `/api/v1/accounting/eqaime/{id}/register-ack` | `corebase.accounting.eqaime.manage` | Record official STS registration Serie & Number from portal. |
| `POST` | `/api/v1/accounting/payments` | `corebase.accounting.payments.create` | Record customer receipt or vendor disbursement (checks Cashless Law limits). |
| `POST` | `/api/v1/accounting/reconcile` | `corebase.accounting.payments.manage` | Reconcile payment lines against open invoice lines. |
| `GET` | `/api/v1/accounting/reports/trial-balance` | `corebase.accounting.reports.read` | Generate Trial Balance (*Dövriyyə-Qalıq Cədvəli*). |
| `GET` | `/api/v1/accounting/reports/balance-sheet` | `corebase.accounting.reports.read` | Generate statutory Balance Sheet (*Mühasibat Balansı*). |
| `GET` | `/api/v1/accounting/reports/profit-loss` | `corebase.accounting.reports.read` | Generate statutory P&L (*Mənfəət və Zərər Hesabatı*). |
| `POST` | `/api/v1/accounting/fx-rates/sync-cbar` | `corebase.accounting.admin` | Trigger manual/scheduled CBAR daily rate sync. |

---

## 3. Pydantic v2 Request & Response Contracts

### 3.1 Journal Entry Posting Contract

```python
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class JournalLineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    account_id: UUID
    party_id: UUID | None = None
    line_number: int = Field(ge=1)
    currency: CurrencyCode
    amount_currency: Decimal = Field(gt=0, decimal_places=6)
    fx_rate: Decimal = Field(default=Decimal("1.00000000"), gt=0, decimal_places=8)
    debit_amount: Decimal = Field(default=Decimal("0.000000"), ge=0, decimal_places=6)
    credit_amount: Decimal = Field(default=Decimal("0.000000"), ge=0, decimal_places=6)
    cost_center: str | None = Field(default=None, max_length=64)
    project_code: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=500)


class JournalEntryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    company_id: UUID
    journal_id: UUID
    period_id: UUID
    entry_date: date
    memo: str | None = Field(default=None, max_length=1000)
    lines: list[JournalLineCreate] = Field(min_length=2)


class JournalEntryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    tenant_id: UUID
    company_id: UUID
    entry_number: str
    entry_date: date
    status: Literal["DRAFT", "PENDING_APPROVAL", "POSTED", "REVERSED"]
    total_debit: Decimal
    total_credit: Decimal
    memo: str | None
    posted_at: str | None
    posted_by_user_id: UUID | None
```

### 3.2 e-Qaimə Export & Acknowledgement Contracts

```python
class EQaimeRegistrationAck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    serie: str = Field(min_length=2, max_length=16, pattern=r"^[A-Z0-9]+$")
    number: str = Field(min_length=1, max_length=32, pattern=r"^[0-9]+$")
    registration_date: date
    sts_response_code: str = Field(default="SUCCESS", max_length=32)


class EQaimeExportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_id: UUID
    document_type: str
    xml_payload: str
    sha256_hash: str
    validation_status: Literal["VALID", "INVALID"]
    xsd_errors: list[str] = []
```

---

## 4. Error Taxonomy (RFC 7807 Problem Details)

All accounting endpoint errors return `application/problem+json` formatted responses:

| Error Code | HTTP Status | Description / Condition |
|---|---|---|
| `UNBALANCED_JOURNAL_ENTRY` | `422 Unprocessable Entity` | Total debit does not equal total credit in base currency. |
| `FISCAL_PERIOD_LOCKED` | `409 Conflict` | Attempted to post into a soft-locked or hard-locked financial period. |
| `CASHLESS_LIMIT_EXCEEDED` | `403 Forbidden` | Cash payment violates the 15,000 / 30,000 AZN monthly ceiling under Law No. 461-VQ. |
| `MAKER_CHECKER_VIOLATION` | `403 Forbidden` | User attempted to approve or post their own draft financial entry. |
| `INVALID_VAT_CALCULATION` | `422 Unprocessable Entity` | VAT line amount does not equal 18% of taxable line total within allowable rounding. |
| `DUPLICATE_FINANCIAL_TRANSACTION` | `409 Conflict` | Idempotency-Key collision with identical or conflicting parameters. |
| `POSTED_RECORD_IMMUTABLE` | `405 Method Not Allowed` | Direct mutation attempted on an already posted financial transaction. |

---

## 5. Domain Event Catalog & Outbox Consumers

Accounting participates in platform event-driven coordination via the transactional outbox:

### 5.1 Events Emitted by Accounting (`corebase_accounting`)
1. `corebase.accounting.journal_entry.posted` (v1): Emitted when a GL entry is finalized and balanced.
2. `corebase.accounting.invoice.posted` (v1): Emitted when a customer invoice is posted; triggers e-Qaimə generation.
3. `corebase.accounting.payment.reconciled` (v1): Emitted when an invoice is fully or partially paid.
4. `corebase.accounting.period.closed` (v1): Emitted when a fiscal period is hard-closed.
5. `corebase.accounting.eqaime.registered` (v1): Emitted when official STS Serie/Number is bound.

### 5.2 Outbox Event Consumers Subscribed to by Accounting
1. **`corebase.sales.order.fulfilled`:** Ingested to auto-generate Draft Customer Invoices.
2. **`corebase.purchase.order.received`:** Ingested to auto-generate Draft Vendor Bills.
3. **`corebase.inventory.stock.moved`:** Ingested by the COGS engine to record inventory valuation journals.
4. **`corebase.helpdesk.ticket.resolved`:** Ingested for billable support hours to generate invoice line items.
