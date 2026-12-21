# AGENTS.md — CoreBase v2 Working Agreement for AI Coding Agents

> **Read this file, `docs/PLAN.md`, and `docs/MASTER_PLAN_2026_2030.md` before writing a single line of code.**
> Explicit instructions from the repository lead (`@Shaeeg`) always override this document.

CoreBase v2 is a clean-slate, Python-first, modular multi-tenant ERP.
- **Primary Owner (~90% of work): `@Shaeeg`** — owns architecture, `core/`, roadmap, design system, primary modules, and all merges to `main`.
- **Occasional Contributors (~10% of work): 3 teammates** — jump in on specific, self-contained tasks delegated by Shaeeg.

The previous v1 codebase is archived read-only in git history at commit `a2eec8f` (`git show a2eec8f:<path>`) for checking edge cases only — **never resurrect v1's 21-package layout, speculative abstractions, or copy-paste old files wholesale**.

---

## 1. Golden Rules for Contributor AI Agents

Because contributors work in this repo intermittently, **review speed and zero surprises matter most**. A PR that takes longer to review than to write hurts the team.

1. **Work ONLY on the assigned task:** Implement exactly what was requested — nothing more. Do not invent "helpful" bonus features, extra endpoints, or speculative abstractions.
2. **State a short plan before editing:** List the exact files you will create/edit, the must-have behavior, and what is explicitly out of scope. Keep the diff tight and surgical.
3. **Mirror existing code 100%:** Before writing a new endpoint, service, test, or UI component, read an existing one written by Shaeeg and match its exact structure, naming, error handling, and style. Never introduce a new pattern or library.
4. **Do NOT touch protected areas unless explicitly asked in the task:**
   - `backend/src/corebase/core/` (DB, RLS, Auth, `PolicyService`, Audit, Outbox, `Party`, `Money`)
   - `backend/src/corebase/app/` (FastAPI wiring, global config, module loading)
   - `frontend/src/theme/` & shared layout shell
   - `pyproject.toml`, `package.json`, lockfiles, CI workflows
   - Existing Alembic migrations (never edit merged migrations; only add a new migration if the task explicitly calls for a schema change)
5. **Never refactor or reformat unrelated files:** Keep `git diff` 100% scoped to your task.
6. **Keep PRs small and demoable:** Aim for focused PRs that Shaeeg can review in 5–10 minutes, with a clear summary of what works and exact commands run.

---

## 2. Locked Technology Stack

Do **not** add frameworks, databases, queues, or dependencies without Shaeeg's explicit approval.

### Backend (Python-first)
- **Runtime & tooling:** Python 3.12+, `uv`, `ruff` (lint + format), `mypy --strict`, `pytest` + `hypothesis`. Cross-platform Linux + Windows (`configure_windows_event_loop()` sets `WindowsSelectorEventLoopPolicy` and uvicorn `SelectorEventLoop` automatically on Windows).
- **HTTP & contracts:** **FastAPI** + **Pydantic v2** (strict models, `extra="forbid"` at API boundaries). FastAPI's OpenAPI 3.1 schema is the single source of truth for frontend types (verified in CI against drift). Swagger/ReDoc/OpenAPI routes are automatically disabled when `COREBASE_ENV=production`.
- **Database:** **PostgreSQL 16+** with **SQLAlchemy 2.x (async)**, `psycopg[binary]`, and **Alembic** (current single head: `20261221_0017`). Forced Row-Level Security (`corebase_app` has `NOBYPASSRLS` and zero `INSERT`/`UPDATE`/`DELETE` on `tenants` or `alembic_version`; `corebase_migrator` credentials live strictly in `/etc/corebase/migrator.env` owned by `root:root` `0600` and never in runtime `app.env`).
- **Security:** Async Argon2id password hashing (`asyncio.to_thread` + dummy hash timing-oracle defense), RFC 6238 **TOTP MFA (2FA)** (`core/totp.py` + `/auth/mfa/*`), opaque hashed `HttpOnly` session cookies + CSRF + active sessions list / `logout-all` + single-use Outbox password reset tokens (`/auth/password-reset/*`), single `PolicyService` authorization choke point (`allowed_company_ids`, scope-aware role creation/assignment, privilege-dominance password reset guard, last active `Tenant Admin` protection), append-only audit log, **Ed25519 asymmetric offline licensing** enforced both at startup and runtime, bounded LRU/FIFO rate limiter + Nginx `limit_req_zone`, async streaming attachments with SHA-256 verification, per-tenant storage quota & locked-record mutation guards (`register_attachment_guard`), Prometheus `/api/v1/metrics`, pure-Python server-side PDF generator (`core/pdf.py`), `defusedxml` for CBAR FX XML, formula-injection escaping in `.xlsx` exports, and `PGPASSFILE` + `pg_dump -Fc` encrypted backup/restore scripts.
- **Extensibility & Core:** Formal **Plugin SDK v1** (`core/plugins.py`, with `education/` registered via `connectors/education_plugin.py`), yearly-resetting document numbering (`INV-YYYY-00001`), line discounts & payment terms, `SalesPrice` lookup, Deal → Quotation connector, Purchase historical AP Aging, and Stock Reservation (Available-To-Promise / ATP).
- **Financial, Costing & Accounting:** Exact `NUMERIC(20,6)` storage with ISO-4217 minor-unit currency rounding (`quantize_currency`, `0.01` `ROUND_HALF_UP`) on document totals/taxes/payments; **AVCO & FIFO inventory costing** (`inventory_fifo_layers`, `unit_cost`/`total_cost`/`balance_value_after`, Valuation Report, product categories/types/barcodes, `product_id` FKs on Sales/Invoice/Purchase lines); **Automatic Subledger → GL Posting Engine** (`connectors/auto_gl.py` via domain-neutral `core/hooks.py` + `acct_company_defaults`, supporting draft/auto-post modes & IAS 21 Realized FX Gain/Loss); **Full Multicurrency IAS 21** (`cbar_rates` persisted daily FX table with holiday fallback, `fx_rate`/`base_debit`/`base_credit`, base-currency Trial Balance/P&L/Balance Sheet across all currencies, `party_id`/`cost_center_id` analytics, draft entry `GET`/`PATCH`/`DELETE`, period-close draft guard, Unrealized FX Revaluation, and `close_fiscal_year` into Retained Earnings); **AZ 2026 Full Localization & Treasury (Faza 2)**: 60-account hierarchical AZ MMUS/IFRS Chart of Accounts + 11 effective-dated 2026 tax rules, General Ledger (`Baş Kitab`), IAS 7 Direct Cash Flow, Party Reconciliation Act (`Üzləşmə Aktı` JSON + PDF), DVX **e-Qaimə XML** generator & `defusedxml` vendor bill importer, **Art. 175 VAT Deposit** (`principal_amount` + `vat_deposit_amount`) creditability engine + multi-sheet Tax Return `.xlsx`, 200k AZN rolling 12m VAT threshold monitor (with 0.5× POS cashless factor), VOEN validator, Profit Tax 75% micro relief (`≥3 employees & 0 DSMF debt`), WHT (`ÖMV`) calculator, **Cashbook (`modules/cash/`)** with KMÖ/KMİ PDF & 15k/30k cashless-law limit warning, **Persisted Bank-Client (`modules/banking/` + `connectors/banking_reconcile.py`)** with SHA-256 deduplicated multi-bank CSV import & 1-click Invoice/Bill reconciliation, and **Expense Advances & Business Trips (`modules/expenses/`)** with automatic AZ per-diem; draft-only invoice/bill voiding; partial & full credit notes; historical `as_of` AR aging; company-scoped isolation; and company-configurable four-eyes SoD (`companies.require_four_eyes` + `trg_acct_je_four_eyes`).
- **HR & AZ 2026–2028 Payroll (Faza 3):** Country-neutral HR Core (`modules/hr/`: departments, staffing table positions with FTE, employees with FIN/SSN/IBAN/sector/VM m. 102 exemptions, monthly timesheets, payroll runs & lines) + effective-dated AZ payroll engine (`localization/az/payroll.py` + `connectors/hr_payroll_az.py`): automatic **2026 (3%) → 2027 (5%) → 2028 (7%)** private non-oil income tax transition, state/oil 14%/25%, tiered DSMF (including 21% >8,000 AZN), İTS (2% / 0.5% >8,000 AZN), İSİ (0.5%+0.5%), AZ Production Calendar, vacation pay (`avg/30.4`), Auto-GL accrual (`721` → `533`/`521`/`522`), Vahid Bəyannamə `.xlsx`, Bank Salary Registry `.csv`, Payslip & Employment Order PDFs, and ƏMAS (`6.1.1`/`6.1.2`) JSON payload.
- **Enterprise Operations & Ecosystem (Faza 4):** **Fixed Assets (`modules/assets/`)** with parallel IFRS straight-line & AZ Tax Code Art. 114 declining balance (7%/20%/25%/10%) monthly depreciation + Auto-GL (`721` → `112`) and Cost Center P&L (`/accounting/cost-center-pnl`); **POS & NKA E-Kassa (`modules/pos/`, `localization/az/ekassa.py`, `connectors/pos_ekassa.py`)** with X/Z-report shifts, split Cash+Card receipts, refunds, and pluggable Omnitech/AzSmart/NBA/Sunmi fiscal drivers; **WMS Lite & Customs YGB Landed Cost (`modules/inventory/wms_router.py`)** with FEFO expiry lots/serials/bins and proportional duty/freight/broker allocation; **Light MRP (`modules/mrp/`, `connectors/mrp_inventory.py`)** with BOMs & Work Orders consuming raw materials at AVCO/FIFO cost and receiving finished goods; and **Public API Keys (`cb_live_...`) & HMAC-SHA256 Outbound Webhooks (`core/webhooks.py`)** delivered via transactional outbox.
- **2027–2030 Compliance, Intelligence & Regional Expansion (Faza 5–6):** **AYNA E-ƏNQ Electronic Waybills** (`transport_waybills` + `localization/az/waybill_enq.py` XML generator), **OECD SAF-T 2.0 E-Audit XML** (`/api/v1/compliance/saft.xml`), **DataMatrix Track & Trace** (`track_trace_codes`), **ESG Scope 1 & 2 Carbon Footprint Ledger** (`esg_emissions`), **1C Bulk JSON Migration Importer** (`/api/v1/compliance/migrate-1c`), **CFO Copilot** (`/api/v1/compliance/cfo-copilot`: 30/60/90-day cashflow forecast + proactive AR/AP/200k VAT/Micro ≥3 headcount/FEFO expiry risk alerts), and **Regional Country Packs** (`GE` Georgia RS.ge, `UZ` Uzbekistan Didox/Soliq, `KZ` Kazakhstan IS ESF in `localization/regional/packs.py`).
- **Background work:** PostgreSQL **transactional outbox** (`corebase.app.worker` entrypoint with 2-phase claim→commit→execute, per-event savepoints, `last_error` recording, dead-lettering of unknown event types, built-in `email.send` mailer & SSRF-guarded HMAC-SHA256 `webhook.deliver` HTTP sender, stateless `X-API-Key: cb_live_...` auth with scope enforcement via `core_lookup_api_key`, native AZ PDF glyphs in `core/pdf.py`, and graceful `SIGTERM`/`SIGINT` drain). No Redis, Kafka, Celery, or Kubernetes.

### Frontend (Tabler Design Language, Two-Level Vertical Tabs)
- **Core:** React 19 + TypeScript (`strict: true`) + Vite + **ESLint** + **Vitest** (`@testing-library/react`).
- **Routing & server state:** **TanStack Query** (with global `401` session-expiry handling, 4xx non-retry, `<QueryError />` banners, and shared lookup hooks in `frontend/src/api/queries.ts`) + permission-gated URL-synced route registry + React `ErrorBoundary` wrappers.
- **API client:** Auto-generated from FastAPI OpenAPI (`openapi-typescript` + `openapi-fetch`). **Never hand-write API types.**
- **Money & safety:** Exact BigInt scaled decimal arithmetic in `frontend/src/components/money.ts` (never `Number(...)` floats on financial previews) and `safeUrl()` (`http:`/`https:` only) for user-supplied external links.
- **UI & styling:** **Tabler / Institutional FinTech design language** with pure neutral slate/zinc surfaces (`#f8fafc` light / `#09090b` dark, zero purple cast), **Deep Cobalt Blue** brand accent (`#1d4ed8` light / `#3b82f6` dark), light crisp neutral sidebar (`#f3f5f8` light / `#0d0d10` dark), Inter font with `tabular-nums`, `@tabler/icons-react` icons, automatic **System / Light / Dark** appearance support + `prefers-reduced-motion`, portaled `<Modal>` (scroll-lock counter, Escape stack, focus trap), `<ConfirmDialog>`, `<ToastProvider>`, `<CommandPalette>` (`Ctrl+K`), `<AsyncCombobox>`, `<DataTable>`, and persisted `activeCompanyId`.
- **Layout (Updated per `@Shaeeg`):** **Unified Collapsible Left Sidebar + In-Page Module Sub-Tabs** — single light neutral collapsible sidebar (`248px` ↔ `72px` icon mode, grouped into Core / Commercial / Operations / Finance & Admin) + in-page horizontal sub-tab strip directly inside each module workspace + expanded `1440px` executive canvas (`15px` comfortable scale, SVG chart kit in `components/charts.tsx`, `StatCard`, illustrated CTA `EmptyState`). Never invent alternate shells or one-off CSS frameworks.
- **i18n:** Complete English (`en`) and Azerbaijani (`az`) dictionaries in `frontend/src/i18n/index.tsx` with locale-aware `formatDate`/`formatDateTime` helpers and `document.documentElement.lang` sync (enforced by `i18n.test.tsx`).

---

## 3. Target Repository Layout & Hard Boundaries

```text
backend/
  pyproject.toml
  alembic.ini
  migrations/versions/
  src/corebase/
    app/            # FastAPI entrypoint, config, module wiring, outbox worker (`worker.py`) (protected)
    core/           # db, rls, auth, policy, audit, outbox, licensing (Ed25519), query helpers, approvals, money, party (protected)
    modules/        # crm/, sales/, invoicing/, inventory/, purchase/, accounting/, cash/, banking/, expenses/, hr/, assets/, pos/, mrp/, education/
    connectors/     # explicit optional bridges between two modules
    localization/   # country packs (az/, ...) behind provider protocols
  tests/            # real PostgreSQL integration, isolation, security hardening, and invariant tests
frontend/
  src/
    api/            # OpenAPI-generated client & types (never hand-edit) + shared hooks (`queries.ts`)
    theme/          # design tokens, typography, app shell (protected)
    components/     # shared UI primitives (`ui.tsx`, `ErrorBoundary.tsx`, `money.ts`, `safeUrl.ts`, `useDebouncedValue.ts`)
    modules/        # <module>/ screens & sub-components (e.g., `education/students/`)
```

### Hard Boundary Rules
1. **`core/` is domain-neutral:** `core/` never imports `modules/`, `connectors/`, or `localization/`, and holds zero country-specific tax/fiscal logic.
2. **No sibling module imports:** `modules/<A>/` never imports `modules/<B>/` or queries another module's tables directly.
3. **Optional connectors only in `connectors/`:** Cross-module bridges verify both modules are enabled/permitted and leave each module 100% functional standalone.
4. **Thin routes, clean services:** Business rules and transactions live in services — never in FastAPI routers or frontend components.

---

## 4. The 10 Non-Negotiable Engineering Invariants

Never weaken or bypass any of these to make a feature or test pass:

1. **Forced PostgreSQL RLS:** Every tenant table has `tenant_id UUID NOT NULL`, `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and a fail-closed policy reading `current_setting('app.tenant_id', true)`. Missing tenant context returns zero rows.
2. **Single authorization choke point:** Every read and write checks `PolicyService` server-side (deny-by-default). UI visibility is never authorization.
3. **Audit by default:** Critical creates, updates, deletes, status transitions, approvals, and permission changes write an audit record in the **same DB transaction**.
4. **Exact decimal math:** All money and stock quantities use `NUMERIC(20,6)` + ISO currency/unit in PostgreSQL and `Decimal` in Python (exact decimal strings in JSON). **Never use `float`.**
5. **Append-only ledgers:** Posted accounting entries and stock ledger rows are immutable. Corrections are always new reversing entries — never `UPDATE` or `DELETE`.
6. **Module independence:** Every module must boot, pass tests, and work completely when sibling modules are disabled.
7. **Concurrency & retry safety:** Document edits check optimistic `version` under row locks; creates, confirmations, and postings accept idempotency/retry keys.
8. **Effective-dated localization:** Country tax rules live in `localization/<cc>/` with effective dates; documents snapshot applied rules.
9. **Transactional outbox:** Emails, webhooks, and async events enqueue inside the same transaction and execute idempotently.
10. **Real PostgreSQL proofs:** Tests run against real PostgreSQL — never SQLite fakes or mocked DB sessions.

---

## 5. Anti-Bloat Rules

- **Small files:** Target **≤400 lines per file**. Split by responsibility (`models.py`, `schemas.py`, `service.py`, `router.py`, `permissions.py`) before files grow bloated.
- **No unnecessary features:** If a feature is not in the task description, do not build it.
- **No dead/fake UI:** Never add preview-only tabs, mock data screens, or non-working buttons.
- **Bounded queries everywhere:** Every list endpoint enforces pagination with a strict max limit and applies search/filters **before** pagination.

---

## 6. Git, Branching & Local Isolation

- Always branch from up-to-date `main`: `<name>/<short-task-slug>` (e.g., `omar/invoice-pdf-export`).
- Never push directly to `main`, never force-push shared branches, never commit `.env` or secrets.
- If a task requires a new Alembic migration: create **1 clean migration** whose `down_revision` points to `main`'s latest single head, and include `tenant_id` + forced RLS for any new tenant table.
- Keep your own local `.env`, PostgreSQL database, and `.data/` directory.

---

## 7. Mandatory Pre-PR Verification Checklist

Actually run every applicable check before finishing — **report exact results honestly and never claim checks you did not run**:

- [ ] `ruff check` and `ruff format --check` pass (0 issues).
- [ ] `mypy` (strict mode) passes (0 errors).
- [ ] `pytest` passes against **real PostgreSQL**, covering:
  - Cross-tenant isolation (Tenant B cannot read/write Tenant A's rows).
  - Exact RBAC positive + negative permission cases.
  - Standalone module behavior (with sibling modules disabled).
  - Concurrency / idempotency / version conflict handling where applicable.
- [ ] If migrations changed: `alembic heads` shows **exactly 1 head** (current: `20261221_0017`) and clean upgrade from empty DB succeeds.
- [ ] If API or frontend changed: OpenAPI exported (`uv run python scripts/export_openapi.py`), client regenerated (`npm run api:gen`), `npm run lint`, `npm run test`, `npm run typecheck`, and `npm run build` all pass with 0 errors; keyboard and mobile widths checked.
- [ ] `git diff --stat` reviewed to confirm zero unrelated file changes.

---

## 8. Continuing on a Second Machine (Quick Handoff)

```bash
git pull origin main
cd backend && uv sync --group dev   # or: python -m venv .venv && pip install -e . --group dev
cd ../frontend && npm ci && npm run build
cd ../backend && uv run python scripts/dev_server.py
```

- **Current baseline (2026-12-21):** **ALL software milestones across Faza 0–6 + Pilot Readiness polish** from `docs/MASTER_PLAN_2026_2030.md` are complete, verified, and merged on `main` (single Alembic head `20261221_0017`, 59/59 real PostgreSQL `pytest` passing, 0 `mypy --strict` errors across 144 files, 0 `ruff` errors across 166 files, 24/24 `vitest` + `eslint` + `tsc` + `vite build` + installable PWA clean):
  - **Faza 0** (`20261221_0010`): Security, RBAC, DB grants, finance invariants, ErrorBoundary/BigInt money.
  - **Faza 1** (`20261221_0011`–`20261221_0012`): AVCO/FIFO costing, Auto-GL, IAS 21 multicurrency, Year-End Close, Plugin SDK v1, TOTP MFA, sessions, password reset, yearly numbering, server PDF, Prometheus `/metrics`, discounts/AP aging/ATP, CommandPalette/DataTable/AsyncCombobox/Toast/AZ polish.
  - **Faza 2** (`20261221_0013`): Full 60-account AZ CoA, GL/Cash Flow/Akt Sverki PDF, DVX e-Qaimə XML export/import, Art. 175 VAT Deposit & Tax Return XLSX, 200k VAT monitor, VOEN/Profit Micro/WHT calculators, Cashbook KMÖ/KMİ, Persisted Bank-Client + 1-click Reconcile, Expenses/Per-Diem + Treasury & Tax Reports UI.
  - **Faza 3** (`20261221_0014`): HR Core, Staffing Table, Timesheets, AZ Production Calendar, Effective-Dated 2026→2027→2028 AZ Payroll Engine, Auto-GL Payroll, Vahid Bəyannamə XLSX, Bank Salary Registry CSV, Payslip & Order PDFs, ƏMAS JSON + dedicated HR & Payroll UI.
  - **Faza 4** (`20261221_0015`): Fixed Assets Art. 114/IFRS + Auto-GL, Cost Center P&L, POS & NKA E-Kassa driver protocol, WMS Lite FEFO Lots & Customs YGB Landed Cost, Light MRP BOM/Work Orders, Public API Keys & HMAC-SHA256 Outbound Webhooks + full UI.
  - **Faza 5–6** (`20261221_0016`): AYNA E-ƏNQ Waybills XML, OECD SAF-T 2.0 E-Audit XML, DataMatrix Track & Trace, ESG Scope 1 & 2 Carbon Footprint, 1C Bulk JSON Migration Importer, CFO Copilot (30/60/90-day Cashflow Forecast & Proactive Risk Engine), Regional Country Packs (`GE`, `UZ`, `KZ`) + CFO Copilot & Compliance UI.
- **Remaining external/live-credential integrations (for pilot deployment phase):** Live bank Open Banking (`bankapi.az` AISP/PISP) credentials, live SİMA İmza / ASAN Finans production certificates, live Meta WhatsApp / Telegram bot tokens, live LLM OCR/VLM provider keys, native offline PWA mobile shells, and multi-server Fleet Control Plane infrastructure.
- **Production license & DB deployment:** Generate an offline Ed25519 keypair once (`uv run python scripts/issue_license.py --generate-keypair`), keep `COREBASE_LICENSE_PRIVATE_KEY` offline, deploy only `COREBASE_LICENSE_PUBLIC_KEY` + `COREBASE_LICENSE_TOKEN` + `corebase_app` URL to `/etc/corebase/app.env`, and keep `COREBASE_DATABASE_MIGRATOR_URL` isolated in `/etc/corebase/migrator.env` (`root:root`, `0600`).
