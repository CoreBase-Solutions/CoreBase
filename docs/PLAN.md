# CoreBase v2 — Long-Term Plan

> **Strategy:** Rebuild CoreBase from zero as a lean, Python-first, modular multi-tenant ERP led primarily by **Shaeeg (~90% of work)**, with **3 occasional contributors (~10%)** picking up well-scoped, delegated tasks. Keep the proven security and accounting invariants from v1 (archived read-only at commit `a2eec8f`) while eliminating unnecessary features, premature abstractions, and bloated code.

---

## 1. Architecture Summary

- **Backend:** Single Python 3.12+ modular monolith (`FastAPI` + `Pydantic v2` + `SQLAlchemy 2.x async` + `Alembic` + `PostgreSQL 16` with forced RLS). Background jobs run via a PostgreSQL transactional outbox worker from the same codebase.
- **Frontend:** `React 19` + `TypeScript` + `Vite` + `TanStack Query` + `Tailwind CSS v4` + **Tabler design language** (`@tabler/icons-react`, Tabler color/spacing tokens) with a **Two-Level Vertical Tabs on Left** layout + OpenAPI-generated TypeScript client (`openapi-typescript` + `openapi-fetch`).
- **Design System (Locked):** Tabler aesthetic implemented cleanly in Tailwind (`frontend/src/theme/tokens.css`) — dark slate far-left module icon rail (`#182433`), crisp white vertical sub-tabs column for the active module, neutral `#f6f8fb` workspace canvas, and `#206bc4` primary accent.
- **Deployment Model (Private Client Servers — Odoo Enterprise Style):** Deployed onto dedicated client Linux servers (`systemd` + Nginx + PostgreSQL 16 + automated encrypted backup/restore) with operator-signed offline license files controlling licensed modules, seat caps, and support expiry — **not** a self-serve multi-tenant SaaS. Multi-tenant RLS remains enforced at the DB level so each client can also host isolated holding companies or subsidiaries cleanly.
- **Launch Market (Azerbaijan-First):** Full English (`en`) and Azerbaijani (`az`) UX, `AZN` defaults, `VÖEN` (Tax ID) fields, `ƏDV 18%` / Simplified Tax rules, IFRS-aligned Azerbaijan National Chart of Accounts, and Output/Input ƏDV summary reporting — all behind clean `localization/az/` protocols with zero country logic inside `core/`.

---

## 2. How Work Is Organized (Primary Owner + Occasional Contributors)

- **Shaeeg (~90%):** Drives the sequential roadmap below — owns architecture, `core/`, design system, primary module implementation, and all merges to `main`.
- **3 Contributors (~10%):** Only take self-contained, pre-scoped issues delegated by Shaeeg (e.g., a specific report, CSV import/export, print layout, email template, or isolated screen) following [AGENTS.md](../AGENTS.md). No permanent multi-track split, so nothing drifts or blocks `main`.
- **Spec-First Rule:** Before building any module or delegating a task, write a 1-page spec listing: (1) must-have day-1 user flows, (2) explicitly out-of-scope items, and (3) exact tables/endpoints.

---

## 3. Sequential Long-Term Roadmap

Build **one complete, commercially usable slice at a time** — finish the necessary workflows before moving to the next phase.

### Phase 0 — Lean Core & Design Handoff (Weeks 1–3)
- Repo bootstrap: `backend/` (`uv`, `ruff`, `mypy --strict`, `pytest`), `frontend/`, GitHub Actions CI with real PostgreSQL 16.
- Database & tenancy: `corebase_migrator` + `corebase_app` (`NOBYPASSRLS`), RLS session context middleware, cross-tenant test harness.
- Identity & security: Argon2id auth, hashed sessions + CSRF, password reset/invites, single `PolicyService` RBAC (tenant/company/branch scopes), append-only audit log.
- Shared primitives: Legal Company & Branch, `Party` (customer/vendor/contact), `Money` (`NUMERIC(20,6)` + currency), `NumberSeries`, `Outbox`, `Approvals`, `FileStorage` port, tenant module activation + consent.
- Frontend shell (once design is chosen): Tailwind design tokens, shadcn/ui primitives, App Shell (sidebar/topbar, company switcher, EN/AZ i18n, login/team/settings), reusable data table, form/money components, OpenAPI client generation.
- **Exit Gate:** Fresh install, login, company/party setup, cross-tenant RLS tests pass on real Postgres, and responsive shell matches your design.

### Phase 1 — Commercial Wedge: CRM + Sales + Invoicing & Payments (Weeks 4–9)
Deliver one complete, sellable end-to-end loop that a real SME can use daily:
- **CRM (essential only):** Contacts, companies (shared `Party`), deals/pipeline stages, notes/activities, CSV customer import.
- **Sales:** Customer price lists, Quotations (create, edit, duplicate, version conflict protection, printable PDF), Convert Quotation → Sales Order, Order confirmation (company numbering + approval threshold), delivery status.
- **Invoicing & Payments:** Customer Invoices (from Sales Order or standalone), credit notes/reversals, partial/full payment recording, unpaid/aging summary, clean printable invoice PDF.
- **Exit Gate:** Full *Lead → Quote → Order → Invoice → Payment* workflow works cleanly end-to-end in browser and real PostgreSQL tests, ready for a pilot customer.

### Phase 2 — Operations Loop: Inventory + Purchase (Weeks 10–16)
Support product-based businesses (trading, retail, warehousing, distribution):
- **Inventory:** Products & units, Warehouses, append-only Stock Ledger (receipts, shipments, inter-warehouse transfers, reversals, physical stock counts, reorder thresholds, stock-by-warehouse & stock-by-product reports).
- **Purchase:** Vendors (shared `Party`), RFQs, Purchase Orders (edit, duplicate, approvals, confirm, cancel, print), Supplier receipts, Vendor bills & supplier payments.
- **Optional Connectors (`connectors/`):**
  - Purchase Receipt → Inventory Stock In (idempotent, exact SKU/unit match).
  - Sales Order → Inventory Stock Out (idempotent, stock availability checked).
  - Standalone guarantee: Sales, Purchase, and Inventory each work 100% independently if siblings are disabled.
- **Exit Gate:** Full procure-to-pay + order-to-cash stock cycle balances to zero under concurrency; standalone mode passes for each module.

### Phase 3 — Financial Core & Azerbaijan Localization Pack (Weeks 17–24)
Turn operations into auditable accounting and unlock the Azerbaijan market:
- **Accounting Core:** Chart of Accounts, Fiscal Years & locked Periods, Journals, Draft → Separate-Reviewer Post → Compensating Reversal, Trial Balance, General Ledger & Account Activity drill-downs.
- **Optional Connectors:** Sales Invoices, Vendor Bills, and Payments generate balanced Accounting journal drafts (never unreviewed silent mutations).
- **Azerbaijan Localization Pack (`localization/az/`):**
  - Effective-dated AZ tax rules (VAT, simplified tax, withholding) behind `TaxRuleProvider`.
  - AZ Chart of Accounts template + statutory report exports.
  - Official-doc-verified e-Qaimə / government adapters (`SOURCES.md`), feature-flagged and auditable.
- **Exit Gate:** Zero country-specific code inside `core/`; accounting & tax invariants proven with property tests + real PostgreSQL tests.

### Phase 4 — Private-Server Production Readiness & v1.0 Launch (Weeks 25–30)
Make CoreBase ready to install, license, and support on dedicated client servers:
- **Signed Offline Licensing (`core/licensing.py`):** HMAC-SHA256 operator-signed license files (`licensed_modules`, `max_users`, `expires_at`, `customer_name`) + CLI license issuer (`scripts/issue_license.py`), distinct from tenant activation.
- **Operations & Reliability:** Outbox worker (`FOR UPDATE SKIP LOCKED`) + pluggable SMTP email delivery, login brute-force rate limiting, structured JSON request logging, security headers, `/health` & `/ready`, Linux `systemd`/Nginx templates, and automated `pg_dump` backup + verified restore scripts.
- **AZ Market Readiness:** Full multi-tab UX across every module (zero 1-tab modules), AZ VAT (Output vs Input ƏDV) reporting, Receivables Aging, and complete `en`/`az` translations.
- **Exit Gate:** Real backup/restore drill, license/rate-limit/worker tests pass on real PostgreSQL 16, and clean production build deploys on a fresh Linux server.

### Phase 5 — Demand-Driven Expansion Modules (Months 8–12)
Add **only** what paying customers actually ask for, one complete module at a time:
- **Expenses** (submit → approve → reimburse, receipts, optional Accounting draft connector)
- **HR Core** (employee directory, departments, leave requests/approvals — defer payroll until legally scoped)
- **Projects & Tasks**, **Helpdesk**, **Documents**, **Appointments**

### Phase 6 — Automation, AI Copilot & Multi-Country Scale (Year 2+)
- Declarative workflow/automation engine running over the transactional outbox through `PolicyService` and `Approvals`.
- Provider-neutral **AI Copilot**: L1 read/analyze/explain + invoice OCR/extraction into validated drafts; L2 human-approved actions (never bypasses `PolicyService` or writes directly to ledgers).
- Country Pack #2 (proving zero `core/` changes) and controlled tenant custom fields once core schemas stabilize.

---

## 4. Reference to v1

All v1 code, ADRs, and edge cases remain readable in git history at commit `a2eec8f` (`git show a2eec8f:<path>`). Use it strictly as a reference when verifying a tricky business rule — never copy v1's structure or bloat.
