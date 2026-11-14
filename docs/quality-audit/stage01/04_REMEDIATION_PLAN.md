# CoreBase ERP — Stage 01 Remediation Plan & Execution Status

**Document ID:** `CBA-STAGE01-RP-20261017`  
**Repository:** `CoreBase ERP`  
**Commit Baseline:** `e9c88b65b57696a65da5a1b6dafe1ba125be0a28`  
**Auditor / Quality Lead:** Principal Software Architect & ERP Quality Lead  
**Plan Status:** **COMPLETED (8 of 8 Findings Remediated & Verified)**  

---

## 1. Remediation Strategy & Guiding Principles

This plan outlines the remediation sequence for the 8 findings identified during Stage 01 Comprehensive Code Review.

Remediation was governed by the following engineering rules:
1. **Safety First:** Remediation changes introduced on the feature branch with zero regression against existing test suites.
2. **Prioritized Execution:** High and Medium severity defects resolved with targeted tests before final sign-off.
3. **Strict Immutability Preservation:** Preserved tenant isolation, forward-only ledger immutability (§41), and financial precision (`NUMERIC(20, 6)`).

---

## 2. Remediation Roadmap & Execution Status

```mermaid
graph TD
    A[FINDING-01: Pagination in Accounting Core - DONE] --> B[FINDING-02: Outbox FOR UPDATE SKIP LOCKED - DONE]
    B --> C[FINDING-04: Decouple DB Connection from Webhook I/O - DONE]
    C --> D[FINDING-03: Async DNS Resolution in Integration Runtime - DONE]
    D --> E[FINDING-05: Web Shell Form Length Validation - DONE]
    E --> F[FINDING-06: Filter Disabled Tenants in TaskQueue & Outbox - DONE]
    F --> G[FINDING-08 & FINDING-07: Config Pool & Forward-Only Migration - DONE]
```

| Order | Finding ID | Severity | Module | Description | Status |
|:---:|:---:|:---:|---|---|:---:|
| **1** | **FINDING-01** | **HIGH** | `corebase_accounting_core` | Implement standard bounded pagination on all accounting collection queries | **COMPLETED** |
| **2** | **FINDING-02** | **MEDIUM** | `corebase_core` | Add `FOR UPDATE SKIP LOCKED` to outbox polling query | **COMPLETED** |
| **3** | **FINDING-04** | **MEDIUM** | `corebase_integration_runtime` | Release DB session before external webhook HTTP calls and retry sleeps | **COMPLETED** |
| **4** | **FINDING-03** | **MEDIUM** | `corebase_integration_runtime` | Non-blocking async DNS resolution in SSRF gate via threadpool | **COMPLETED** |
| **5** | **FINDING-05** | **LOW** | `corebase_core` | Add string length guards on web shell login form input parsing | **COMPLETED** |
| **6** | **FINDING-06** | **LOW** | `corebase_core` | Filter `disabled_at IS NULL` in TaskQueue & Outbox scanners, guard enqueue | **COMPLETED** |
| **7** | **FINDING-08** | **INFO** | `corebase_core` | Add explicit pool configuration parameters to `Settings` and engine | **COMPLETED** |
| **8** | **FINDING-07** | **INFO** | `corebase_core` | Align Migration 0012 downgrade message to forward-only doctrine (§41) | **COMPLETED** |

---

## 3. Step-by-Step Technical Execution Record

### Priority 1: FINDING-01 — Add Pagination to Accounting Core Endpoints
- **Target Files:**
  - `packages/python/corebase_accounting_core/api.py`
  - `packages/python/corebase_accounting_core/services.py`
- **Execution:**
  - `services.py`: Added `limit: int = DEFAULT_LIMIT, offset: int = 0` to `list_accounts`, `list_periods`, `list_journals`, `list_entries`. Added `.order_by(..., id.asc())` tie-breaker and `.limit(limit).offset(offset)`.
  - `api.py`: Added `page: Annotated[Page, Depends(Page)]` to all four list routes. Kept response model as `list[...]` for platform contract compliance.
  - Added real PostgreSQL test `test_accounting_list_apis_bounded_pagination` in `tooling/python/pg_test_harness/tests/test_accounting_gates.py`.

### Priority 2: FINDING-02 — Add `FOR UPDATE SKIP LOCKED` to Outbox Polling
- **Target File:**
  - `packages/python/corebase_core/events.py`
- **Execution:**
  - Appended `ORDER BY occurred_at ASC, id ASC LIMIT 100 FOR UPDATE SKIP LOCKED` in `OutboxDispatcher._poll_tenant`.
  - Added real PostgreSQL test `test_outbox_concurrent_workers_skip_locked_no_duplicates` in `test_platform_services.py` proving zero duplicate events across concurrent workers.

### Priority 3: FINDING-04 — Decouple Database Connection from External Webhook Egress
- **Target File:**
  - `packages/python/corebase_integration_runtime/dispatcher.py`
- **Execution:**
  - Refactored `WebhookDispatcher` to execute external HTTP POST and backoff `asyncio.sleep` with zero database connections open.
  - Brief read transaction for credentials/subscriptions; in-flight memory claims for worker threads; separate brief logging transactions for attempt outcomes; DB partial unique index `uq_integration_webhook_deliveries_success` structural backstop.
  - Verified with `test_webhook_gates.py` (13 passed in 46.46s).

### Priority 4: FINDING-03 — Asynchronous DNS Resolution for SSRF Protection
- **Target File:**
  - `packages/python/corebase_integration_runtime/endpoint_delivery.py`
- **Execution:**
  - Implemented `is_safe_delivery_endpoint_async` wrapping `socket.getaddrinfo` via `asyncio.to_thread`.
  - Preserved DNS rebinding protection and address validation fail-closed posture. Retained synchronous `is_safe_delivery_endpoint`.

### Priority 5: FINDING-05 — Web Shell Form Length Validation
- **Target File:**
  - `packages/python/corebase_core/api/web.py`
- **Execution:**
  - In `login_submit`, checked `len(tenant_slug) > 100 or len(email) > 320 or len(password) > 200`. Immediately returns uniform 401 `_render_login_error`.
  - Added automated test `test_web_login_oversized_input_rejection` in `test_security_gates.py`.

### Priority 6: FINDING-06 — Exclude Disabled Tenants in TaskQueue and Outbox
- **Target Files:**
  - `packages/python/corebase_core/jobs.py`
  - `packages/python/corebase_core/events.py`
  - `packages/python/corebase_integration_runtime/dispatcher.py`
- **Execution:**
  - Added `Tenant.disabled_at.is_(None)` filter to `TaskQueue._scan_tenants` and `TaskQueue.claim_due`. Added `enqueue` active guard.
  - Added `WHERE disabled_at IS NULL` to outbox scanner and webhook dispatcher.
  - Added automated test `test_disabled_tenant_excluded_from_job_and_outbox_processing` in `test_platform_services.py`.

### Priority 7 & 8: FINDING-08 & FINDING-07 — Pool Configuration & Forward-Only Migration
- **Target Files:**
  - `packages/python/corebase_core/settings.py`
  - `packages/python/corebase_core/db.py`
  - `packages/python/corebase_core/migrations/versions/20261017_0012_phase8_accounting_core.py`
- **Execution:**
  - Added `db_pool_size = 20`, `db_max_overflow = 20`, `db_pool_timeout = 30.0`, `db_pool_recycle = 1800` to `Settings`. Passed to `create_async_engine`.
  - Aligned Migration 0012 downgrade message to: `"Phase 8.1 migration chain is forward-only (§41)"`. Verified with `test_migration_0012_proofs.py`.

---

## 4. Verification Summary

- **Code Review:** Completed for all modified files.
- **Security Check:** SSRF, tenant isolation, auth bounds verified (including multi-byte Unicode, oversized strings, and uniform 401 response).
- **Full Test Suite:** 807 passed (448 package tests + 359 pg_test_harness tests), 0 failures.
- **Linters & Types:** Ruff 0 violations, Mypy 0 issues in 206 source files.

