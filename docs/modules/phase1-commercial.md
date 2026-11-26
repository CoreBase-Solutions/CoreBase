# Phase 1 Spec — Commercial Wedge (CRM + Sales + Invoicing & Payments)

> **Goal:** Deliver one complete, commercially sellable end-to-end revenue workflow for SMEs:
> `Deal (CRM) → Quotation → Sales Order (Sales) → Customer Invoice → Payment / Credit Note (Invoicing)`.

## 1. Must-Have Day-1 User Flows

### CRM (`modules/crm/`)
- Manage **Deals** linked to shared `core.Party` customers, moving cleanly through pipeline stages (`new` → `qualified` → `proposal` → `won` | `lost`) with exact expected value (`NUMERIC(20,6)` + currency), expected close date, and owner.
- Log **Activities** (`note`, `call`, `meeting`, `email`) on any Party or Deal.
- Filter deals by stage, owner, or literal search before pagination.

### Sales (`modules/sales/`)
- Maintain **Customer Price Lists** (customer + product code + currency + exact unit price).
- Create, edit (optimistic `version` lock), duplicate, and cancel **Quotations** with ordered line items (`line_no`, `item_code`, `description`, `quantity`, `unit`, `unit_price`, `tax_rate`, exact computed `line_total` & totals) and retry-safe `idempotency_key`.
- Convert an open Quotation → draft **Sales Order** (idempotent — duplicate conversions return the same order).
- Edit draft Sales Orders (version-checked), **Confirm** (allocates company-scoped `SO-00001` via `core.NumberSeries`), mark **Delivered**, or **Cancel** drafts.

### Invoicing & Payments (`modules/invoicing/`)
- Create standalone **Customer Invoices** (or via optional connector from a confirmed Sales Order) with ordered line items, tax calculation, due date, and retry-safe `idempotency_key`.
- **Issue** a draft invoice (allocates company-scoped `INV-00001`, locks lines immutably).
- Record **Partial or Full Payments** (rejects overpayment, exact `NUMERIC(20,6)` math, auto-transitions `issued` → `partially_paid` → `paid`, retry-safe `idempotency_key`).
- Issue a **Credit Note** (linked reversing invoice with `doc_type='credit_note'`) or **Void** an unpaid draft/issued invoice.
- View **Unpaid / Overdue Summary** by currency (never summing across currencies) and print clean invoice layouts.

### Optional Connector (`connectors/sales_invoicing.py`)
- `POST /api/v1/sales/orders/{order_id}/create-invoice` — requires BOTH `sales` and `invoicing` enabled & permitted; derives customer, company, currency, and exact lines into a draft Invoice with idempotent key `so:<order_id>` so re-clicks return the same invoice.

## 2. Explicitly Out of Scope (Phase 1)
- No inventory reservation or stock deduction (Phase 2).
- No automated accounting journal posting or e-Qaimə submission (Phase 3).
- No email marketing campaigns, lead-scoring AI, or telephony integrations.
- No multi-currency FX conversion (each document uses one explicit ISO currency; summaries group by currency).

## 3. Module Isolation & Invariants
- Zero cross-module foreign keys or imports: `crm`, `sales`, and `invoicing` reference ONLY `core` tables (`tenants`, `companies`, `users`, `parties`) and their own tables.
- Every table enforces forced PostgreSQL RLS (`tenant_id NOT NULL`), exact `NUMERIC(20,6)`, atomic `AuditService` entries, and `PolicyService` RBAC + module consent.
