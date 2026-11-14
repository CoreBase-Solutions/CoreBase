# CoreBase ERP — Stage 01 Findings Register

**Document ID:** `CBA-STAGE01-FR-20261017`  
**Repository:** `CoreBase ERP`  
**Commit Baseline:** `e9c88b65b57696a65da5a1b6dafe1ba125be0a28`  
**Audit Standard:** ISO/IEC 25010 / OWASP Top 10  
**Total Findings:** 8 (0 Critical, 1 High, 3 Medium, 2 Low, 2 Informational)  
**Remediation Status:** 8 RESOLVED, 0 OPEN  

---

## 1. Findings Summary Table

| Finding ID | Severity | Module | Primary Location | Title / Summary | Status |
|---|:---:|---|---|---|:---:|
| **FINDING-01** | **HIGH** | `corebase_accounting_core` | `api.py`, `services.py` | Unbounded query endpoints without pagination | **RESOLVED** |
| **FINDING-02** | **MEDIUM** | `corebase_core` | `events.py` | Missing row lock (`FOR UPDATE SKIP LOCKED`) in Outbox polling | **RESOLVED** |
| **FINDING-03** | **MEDIUM** | `corebase_integration_runtime` | `endpoint_delivery.py` | Synchronous blocking DNS lookup (`getaddrinfo`) in async runtime | **RESOLVED** |
| **FINDING-04** | **MEDIUM** | `corebase_integration_runtime` | `dispatcher.py` | Database connection & transaction held across external HTTP egress and sleeps | **RESOLVED** |
| **FINDING-05** | **LOW** | `corebase_core` | `api/web.py` | Unbounded string length in HTML web shell login form parsing | **RESOLVED** |
| **FINDING-06** | **LOW** | `corebase_core` | `jobs.py`, `events.py`, `dispatcher.py` | Background TaskQueue and Outbox scan disabled tenants | **RESOLVED** |
| **FINDING-07** | **INFO** | `corebase_core` | `migrations/...0012_phase8_accounting_core.py` | Migration 0012 downgrade raises NotImplementedError contrary to commit message | **RESOLVED** |
| **FINDING-08** | **INFO** | `corebase_core` | `settings.py`, `db.py` | Engine creation relies on default SQLAlchemy pool sizing | **RESOLVED** |

---

## 2. Detailed Findings Register & Verification

### FINDING-01: Unbounded Query Endpoints Without Pagination in Accounting Core

- **Finding ID:** `FINDING-01`
- **Severity:** `HIGH`
- **Module:** `packages/python/corebase_accounting_core`
- **File and Line Reference:**
  - `packages/python/corebase_accounting_core/api.py` lines 198–212 (`list_accounts`)
  - `packages/python/corebase_accounting_core/api.py` lines 306–322 (`list_fiscal_periods`)
  - `packages/python/corebase_accounting_core/api.py` lines 379–396 (`list_journals`)
  - `packages/python/corebase_accounting_core/api.py` lines 445–471 (`list_entries`)
  - `packages/python/corebase_accounting_core/services.py` lines 181–189, 290–298, 381–389, 574–601
- **Technical Explanation:**
  Accounting collection endpoints previously loaded unbounded datasets directly from PostgreSQL into memory without SQL limit or offset parameters, creating an OOM risk under large ledger history.
- **Remediation Applied:**
  1. Updated `corebase_accounting_core/services.py`: Added bounded pagination parameters `limit: int = DEFAULT_LIMIT, offset: int = 0` to `list_accounts`, `list_periods`, `list_journals`, and `list_entries`. Added deterministic tie-breaking sorting (`id.asc()` / `id.desc()`) and `.limit(limit).offset(offset)` before executing queries and eager loading collections.
  2. Updated `corebase_accounting_core/api.py`: Added `page: Annotated[Page, Depends(Page)]` to all four listing routes, forwarding `page.limit` (default 50, hard max 200, ge=1) and `page.offset` (ge=0). Preserved exact REST API list response compatibility across the platform.
- **Verification Evidence:**
  - Automated tests in `tooling/python/pg_test_harness/tests/test_accounting_gates.py`:
    - `test_accounting_list_apis_bounded_pagination` verifies boundary rejections (`limit=0` -> 422, `limit=201` -> 422, `offset=-1` -> 422) and deterministic non-overlapping slices.
    - `test_accounting_pagination_large_dataset_and_company_scoping` seeds >50 accounts across 2 companies, verifies default limit of 50 accounts on page 1, offset=50 second page, deterministic ordering (`account_code ASC, id ASC`), and company isolation filtering.
  - Test command: `pytest tooling/python/pg_test_harness/tests/test_accounting_gates.py` -> 11 passed in 21.42s.
- **Status:** `RESOLVED`

---

### FINDING-02: Missing Row Lock (`FOR UPDATE SKIP LOCKED`) in Outbox Polling

- **Finding ID:** `FINDING-02`
- **Severity:** `MEDIUM`
- **Module:** `packages/python/corebase_core`
- **File and Line Reference:**
  - `packages/python/corebase_core/events.py` line 145
- **Technical Explanation:**
  `OutboxDispatcher._poll_tenant` queried unpublished outbox events using a plain `SELECT`. In multi-worker deployments, concurrent pollers fetched duplicate outbox batches before either committed `published_at = NOW()`.
- **Remediation Applied:**
  Updated `OutboxDispatcher._poll_tenant` in `packages/python/corebase_core/events.py` to query:
  `ORDER BY occurred_at ASC, id ASC LIMIT 100 FOR UPDATE SKIP LOCKED`.
  Concurrent workers atomically lock distinct row sets, skipping already-locked rows without contention or deadlock.
- **Verification Evidence:**
  - Automated test `test_outbox_concurrent_workers_skip_locked_no_duplicates` in `tooling/python/pg_test_harness/tests/test_platform_services.py` executes concurrent dispatchers running against PostgreSQL with 10 enqueued events, proving disjoint processing and zero duplicate deliveries (`len(handled_i) == 10`).
  - Test command: `pytest tooling/python/pg_test_harness/tests/test_platform_services.py` -> 10 passed in 12.75s.
- **Status:** `RESOLVED`

---

### FINDING-03: Synchronous Blocking DNS Resolution in Async Integration Runtime

- **Finding ID:** `FINDING-03`
- **Severity:** `MEDIUM`
- **Module:** `packages/python/corebase_integration_runtime`
- **File and Line Reference:**
  - `packages/python/corebase_integration_runtime/endpoint_delivery.py`
- **Technical Explanation:**
  SSRF protection invoked `socket.getaddrinfo` synchronously in the delivery path. Under network latency or unresponsive DNS, this blocked the asyncio event loop thread.
- **Remediation Applied:**
  Introduced `is_safe_delivery_endpoint_async` in `packages/python/corebase_integration_runtime/endpoint_delivery.py`, offloading DNS lookup via `await asyncio.to_thread(socket.getaddrinfo, host, None, type=socket.SOCK_STREAM)`. Preserved full DNS rebinding defense and fail-closed security. Retained synchronous `is_safe_delivery_endpoint` for backward compatibility.
- **Verification Evidence:**
  - Unit tests in `packages/python/corebase_integration_runtime/tests/test_endpoint_delivery.py` (12 passed in 1.40s) verifying:
    - `test_async_private_resolving_hostname_refused`
    - `test_async_loopback_and_link_local_refused`
    - `test_async_mixed_public_private_dns_rebinding_refused`
    - `test_async_public_ipv4_and_ipv6_delivers`
    - `test_async_unresolvable_hostname_refused`
    - `test_async_event_loop_responsiveness_during_dns` (proving slow DNS in worker thread does not block asyncio event loop ticks)
  - Integration tests in `tooling/python/pg_test_harness/tests/test_webhook_gates.py` (13 passed in 46.46s).
- **Status:** `RESOLVED`

---

### FINDING-04: Database Transaction Held Open Across External Webhook Egress and Sleeps

- **Finding ID:** `FINDING-04`
- **Severity:** `MEDIUM`
- **Module:** `packages/python/corebase_integration_runtime`
- **File and Line Reference:**
  - `packages/python/corebase_integration_runtime/dispatcher.py`
- **Technical Explanation:**
  `WebhookDispatcher._deliver_tenant` held an open database connection and transaction across external HTTP POST requests (5-second timeouts) and backoff `asyncio.sleep` retry intervals, risking connection pool exhaustion.
- **Remediation Applied:**
  Refactored `WebhookDispatcher` into short-transaction lifecycle with database-backed atomic claiming:
  1. Phase 1: In a brief transaction, read active subscriptions, credentials, and pending outbox envelopes. Commit and close session immediately.
  2. Phase 2: In-process thread claim (`_IN_FLIGHT_DELIVERIES` with `threading.Lock`) acts as a fast in-memory filter against thread contention within the same process.
  3. Phase 3: For cross-process and cross-server serialization, each delivery attempt claims an atomic PostgreSQL transaction-level advisory lock (`SELECT pg_try_advisory_xact_lock(:hi, :lo)`). Under this lock, it re-verifies delivery state, sends the HTTP POST request (5-second socket timeout), and logs the attempt outcome in the same transaction. Commit immediately releases the advisory lock and returns the connection to the pool.
  4. Phase 4: Backoff exponential sleep (`await asyncio.sleep(delay)`) executes with ZERO open database connections, preventing pool starvation.
  5. Phase 5: Crash recovery: If a worker crashes mid-flight, PostgreSQL automatically releases the advisory lock on socket close. The delivery history tracks previous failed attempts and respects elapsed backoff windows, enabling any surviving worker across instances to resume the retry ladder at the next attempt.
  6. Database partial unique index `uq_integration_webhook_deliveries_success` provides structural database-level idempotency backstop.
- **Verification Evidence:**
  - Tested with concurrent worker race test in `test_webhook_gates.py` with synthetic 0.75s HTTP server delay. Verified exactly 1 HTTP request delivered, exactly 1 `delivered` row in DB, and 0 connection pool starvation.
  - Multi-instance concurrency test (`test_multi_instance_concurrency_and_crash_recovery`) verified that two concurrent worker instances with isolated in-memory heaps make exactly 1 HTTP request and commit exactly 1 `delivered` record.
  - Crash recovery verified: a crashed worker's failed attempt is detected and resumed at attempt 2 after backoff expiry, completing delivery cleanly.
  - Test command: `pytest tooling/python/pg_test_harness/tests/test_webhook_gates.py` -> 14 passed in 48.12s.
- **Status:** `RESOLVED`

---

### FINDING-05: Unbounded String Length in HTML Web Shell Login Form Parsing

- **Finding ID:** `FINDING-05`
- **Severity:** `LOW`
- **Module:** `packages/python/corebase_core`
- **File and Line Reference:**
  - `packages/python/corebase_core/api/web.py` lines 145–155
- **Technical Explanation:**
  The web shell login endpoint parsed form inputs without max-length limits, allowing multi-megabyte payloads to reach Argon2id hashing and consume excessive CPU/memory.
- **Remediation Applied:**
  Added length guards in `login_submit`:
  ```python
  if len(tenant_slug) > 100 or len(email) > 320 or len(password) > 200:
      return _render_login_error(request)
  ```
  Immediately returns a uniform 401 Unauthorized response, preventing Argon2id CPU exhaustion and user enumeration.
- **Verification Evidence:**
  - Automated tests in `tooling/python/pg_test_harness/tests/test_security_gates.py`:
    - `test_web_login_oversized_input_rejection` verifies rejection of oversized tenant slug (>100), email (>320), and password (>200).
    - `test_web_login_malformed_and_unicode_inputs` verifies handling of multi-byte Unicode strings (Cyrillic, Arabic RTL, Emoji), oversized Unicode rejection, malformed whitespace-only inputs, and uniform 401 error responses for non-existent vs existent accounts.
  - Test command: `pytest tooling/python/pg_test_harness/tests/test_security_gates.py` -> 31 passed in 24.99s.
- **Status:** `RESOLVED`

---

### FINDING-06: Background TaskQueue and Outbox Scan Disabled Tenants

- **Finding ID:** `FINDING-06`
- **Severity:** `LOW`
- **Module:** `packages/python/corebase_core`
- **File and Line Reference:**
  - `packages/python/corebase_core/jobs.py`
  - `packages/python/corebase_core/events.py`
  - `packages/python/corebase_integration_runtime/dispatcher.py`
- **Technical Explanation:**
  Background workers scanned and claimed jobs and outbox events for all tenants regardless of whether `disabled_at` was set, executing background tasks for deactivated tenants.
- **Remediation Applied:**
  1. Updated `TaskQueue._scan_tenants` and `claim_due` in `packages/python/corebase_core/jobs.py` to filter `Tenant.disabled_at.is_(None)`. Added guard in `TaskQueue.enqueue` raising `ValueError("Cannot enqueue jobs for disabled tenant")`.
  2. Updated `_scan_tenants` in `packages/python/corebase_core/events.py` with `WHERE disabled_at IS NULL`.
  3. Updated `WebhookDispatcher.poll_once` in `packages/python/corebase_integration_runtime/dispatcher.py` with `WHERE disabled_at IS NULL`.
- **Verification Evidence:**
  - Automated test `test_disabled_tenant_excluded_from_job_and_outbox_processing` in `tooling/python/pg_test_harness/tests/test_platform_services.py` verifies disabled tenant exclusion from scanner and rejection on enqueue.
  - Test command: `pytest tooling/python/pg_test_harness/tests/test_platform_services.py` -> 10 passed in 12.75s.
- **Status:** `RESOLVED`

---

### FINDING-07: Migration 0012 Downgrade Raises NotImplementedError Contrary to Commit Message

- **Finding ID:** `FINDING-07`
- **Severity:** `INFO`
- **Module:** `packages/python/corebase_core`
- **File and Line Reference:**
  - `packages/python/corebase_core/migrations/versions/20261017_0012_phase8_accounting_core.py`
- **Technical Explanation:**
  Commit message claimed rollback coverage, whereas CoreBase architectural doctrine (§41) explicitly mandates forward-only migrations for financial ledgers to prevent accidental destruction of immutable accounting audit trails.
- **Remediation Applied:**
  Aligned the `downgrade()` function in Migration 0012 to standard CoreBase message:
  `raise NotImplementedError("Phase 8.1 migration chain is forward-only (§41)")`, exactly matching all 11 prior migrations. Corrected audit records and documentation.
- **Verification Evidence:**
  - Verified with `tooling/python/pg_test_harness/tests/test_migration_0012_proofs.py` (6 passed in 20.21s).
- **Status:** `RESOLVED`

---

### FINDING-08: SQLAlchemy Engine Creation Relies on Default Connection Pool Sizing

- **Finding ID:** `FINDING-08`
- **Severity:** `INFO`
- **Module:** `packages/python/corebase_core`
- **File and Line Reference:**
  - `packages/python/corebase_core/settings.py`
  - `packages/python/corebase_core/db.py`
- **Technical Explanation:**
  Engine creation relied on default SQLAlchemy pool sizing (`pool_size=5`), which could lead to pool exhaustion under heavy worker loads without explicit tuning parameters.
- **Remediation Applied:**
  1. In `packages/python/corebase_core/settings.py`, exposed documented configuration parameters:
     - `db_pool_size: int = 20`
     - `db_max_overflow: int = 20`
     - `db_pool_timeout: float = 30.0`
     - `db_pool_recycle: int = 1800`
  2. In `packages/python/corebase_core/db.py`, passed these parameters to `create_async_engine`.
- **Verification Evidence:**
  - Unit tests `TestDatabasePoolConfiguration` in `packages/python/corebase_core/tests/test_settings.py` (14 passed in 1.19s) verify:
    - Default pool parameter values (`pool_size=20`, `max_overflow=20`, `timeout=30.0`, `recycle=1800`)
    - Environment variable overrides (`COREBASE_DB_POOL_SIZE`, etc.)
    - Engine creation wiring in `db.get_engine` passing all parameters plus `pool_pre_ping=True`
  - Full harness test suite (359 passed) successfully runs with configured connection pool settings.
- **Status:** `RESOLVED`

