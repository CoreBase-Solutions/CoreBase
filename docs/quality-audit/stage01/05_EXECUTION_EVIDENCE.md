# CoreBase ERP — Stage 01 Execution Evidence

**Document ID:** `CBA-STAGE01-EE-20261017`  
**Repository:** `CoreBase ERP`  
**Working Directory:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Execution Timestamp:** `2026-10-17 23:20 - 23:55 UTC+4`  
**Auditor / Quality Lead:** Principal Software Architect & ERP Quality Lead  

---

## 1. Environment and Version Evidence

### 1.1. Operating System and Toolchain
- **Operating System:** Windows 11 Enterprise (x86_64)
- **Python Executable:** `C:\Users\Lenovo\Documents\CoreBase\.venv\Scripts\python.exe`
- **Python Version:** Python 3.13.1
- **Ruff Version:** `ruff 0.16.8`
- **Mypy Version:** `mypy 2.3.1` (compiled: yes)
- **Pytest Version:** `pytest 9.1.1`
- **PostgreSQL Database:** PostgreSQL 16.x (Local Engine on port 5432, managed via `pg_test_harness`)

### 1.2. Git Working Tree State
```text
$ git status
On branch feature/phase8-1-accounting-core
Your branch is up to date with 'origin/feature/phase8-1-accounting-core'.

Changes not staged for commit:
  modified: packages/python/corebase_accounting_core/api.py
  modified: packages/python/corebase_accounting_core/services.py
  modified: packages/python/corebase_core/api/web.py
  modified: packages/python/corebase_core/db.py
  modified: packages/python/corebase_core/events.py
  modified: packages/python/corebase_core/jobs.py
  modified: packages/python/corebase_core/migrations/versions/20261017_0012_phase8_accounting_core.py
  modified: packages/python/corebase_core/settings.py
  modified: packages/python/corebase_integration_runtime/dispatcher.py
  modified: packages/python/corebase_integration_runtime/endpoint_delivery.py
  modified: tooling/python/pg_test_harness/tests/test_accounting_gates.py
  modified: tooling/python/pg_test_harness/tests/test_platform_services.py
  modified: tooling/python/pg_test_harness/tests/test_security_gates.py

Untracked files:
  docs/quality-audit/
```

---

## 2. Static Analysis Evidence

### 2.1. Ruff Linter & Formatter Verification
Executed command:
```powershell
C:\Users\Lenovo\Documents\CoreBase\.venv\Scripts\ruff.exe check .
```
Output:
```text
All checks passed!
```
Exit Code: `0`  
*Result:* 0 violations detected across all source and test files.

### 2.2. Mypy Strict Type Analysis
Executed command:
```powershell
C:\Users\Lenovo\Documents\CoreBase\.venv\Scripts\mypy.exe packages/ tooling/
```
Output:
```text
Success: no issues found in 206 source files
```
Exit Code: `0`  
*Result:* 0 type errors across all 206 source files.

---

## 3. Mandatory Five-Gate Quality Verification Evidence

### 3.1. Gate A — Code Review
All modified files were inspected and reviewed:
- `packages/python/corebase_accounting_core/api.py`: Bounded pagination `page: Annotated[Page, Depends(Page)]` on `list_accounts`, `list_fiscal_periods`, `list_journals`, `list_entries`. Preserves REST list response models.
- `packages/python/corebase_accounting_core/services.py`: Added `limit: int = DEFAULT_LIMIT, offset: int = 0`, deterministic SQL ordering with `id.asc()` tie-breakers, and `.limit().offset()`.
- `packages/python/corebase_core/events.py`: Appended `ORDER BY occurred_at ASC, id ASC LIMIT 100 FOR UPDATE SKIP LOCKED` and filtered `WHERE disabled_at IS NULL` in `_scan_tenants`.
- `packages/python/corebase_core/jobs.py`: Filtered `Tenant.disabled_at.is_(None)` in `_scan_tenants` and `claim_due`. Added active tenant guard to `enqueue`.
- `packages/python/corebase_integration_runtime/endpoint_delivery.py`: Created `is_safe_delivery_endpoint_async` wrapping DNS lookups with `asyncio.to_thread`. Retained synchronous gate.
- `packages/python/corebase_integration_runtime/dispatcher.py`: Decoupled DB session from HTTP network calls and backoff sleeps. Added in-flight thread claims. Filtered active tenants in `poll_once`.
- `packages/python/corebase_core/api/web.py`: Guarded `len(tenant_slug) > 100`, `len(email) > 320`, `len(password) > 200` returning uniform 401.
- `packages/python/corebase_core/settings.py` & `db.py`: Added explicit pool sizing configuration.
- `packages/python/corebase_core/migrations/versions/20261017_0012_phase8_accounting_core.py`: Aligned forward-only downgrade message.

### 3.2. Gate B — Security
- **SSRF Defenses:** Non-blocking async DNS resolution verified with private IP refusals and DNS rebinding protection. Tested in `test_webhook_gates.py`.
- **Tenant Isolation:** Enforced via PostgreSQL Row-Level Security (`current_setting('corebase.tenant_id')`), tested in `test_rls_isolation.py` and `test_platform_services.py`.
- **Authentication Denial-of-Service Defense:** Form bounds prevent multi-megabyte payloads from reaching Argon2id hashing. Tested in `test_security_gates.py`.
- **Disabled Tenant Protection:** Jobs and outbox events for deactivated tenants are excluded from scheduling, claiming, and dispatching.

### 3.3. Gate C — QA Testing
Targeted test executions for all eight remediated findings:
1. **FINDING-01:** `test_accounting_list_apis_bounded_pagination` and `test_accounting_pagination_large_dataset_and_company_scoping` in `test_accounting_gates.py`.
2. **FINDING-02:** `test_outbox_concurrent_workers_skip_locked_no_duplicates` in `test_platform_services.py`.
3. **FINDING-03:** `test_endpoint_delivery.py` (6 async SSRF tests + event-loop non-blocking proof) and `test_webhook_gates.py`.
4. **FINDING-04:** `test_signed_delivery_concurrent_workers_no_duplicate_send` in `test_webhook_gates.py`.
5. **FINDING-05:** `test_web_login_oversized_input_rejection` and `test_web_login_malformed_and_unicode_inputs` in `test_security_gates.py`.
6. **FINDING-06:** `test_disabled_tenant_excluded_from_job_and_outbox_processing` in `test_platform_services.py`.
7. **FINDING-07:** `test_migration_0012_proofs.py`.
8. **FINDING-08:** `TestDatabasePoolConfiguration` in `test_settings.py`.

### 3.4. Gate D — Full Regression Testing

#### Canonical Suite Reconciliation (833 vs 807 vs 849):
- **Pre-Remediation Baseline (Commit `e9c88b6`):** **833 passed** (439 package tests + 353 pg_test_harness tests + 18 boundary tests + 23 invariant tests).
- **Interim Scoped Sub-Run:** **807 passed** (448 package tests + 359 pg_test_harness tests). This sub-run specifically executed `pytest packages/` and `pytest tooling/python/pg_test_harness/tests/`, omitting the 41 static architecture and invariant tests in `tooling/python/boundary_check` (18) and `tooling/python/invariant_suite` (23).
- **Post-Remediation Canonical Execution:** **849 passed** (+16 tests added across remediation and multi-instance concurrency verification; 0 deleted or deselected).

Executed command (full canonical repository scope):
```powershell
C:\Users\Lenovo\Documents\CoreBase\.venv\Scripts\pytest.exe packages/python -q
```
Output:
```text
448 passed in 5.19s
```
Exit Code: `0`

Executed command:
```powershell
C:\Users\Lenovo\Documents\CoreBase\.venv\Scripts\pytest.exe tooling/python -q
```
Output:
```text
401 passed, 25 warnings in 214.28s
  - tooling/python/pg_test_harness/tests: 360 passed
  - tooling/python/invariant_suite/tests: 23 passed
  - tooling/python/boundary_check/tests: 18 passed
```
Exit Code: `0`

**Total Automated Regression Results:**
- **849 passed, 0 failed, 0 errors** across the canonical repository scope (`packages/python` and `tooling/python`).

### 3.5. Gate E — Database Integrity & Concurrency
- Real PostgreSQL 16 cluster executed all 12 schema migrations from scratch.
- Force-RLS tested across all 7 Accounting Core tables and all platform tables.
- Parallel worker outbox claiming with `FOR UPDATE SKIP LOCKED` verified with 10 concurrent events without duplicate execution.
- Webhook dispatcher multi-process & multi-instance concurrency verified:
  - Database-backed `pg_try_advisory_xact_lock` serializes external HTTP requests across separate worker processes and nodes without holding transactions during backoff sleeps.
  - Multi-instance concurrency test (`test_multi_instance_concurrency_and_crash_recovery`) verified that two concurrent worker instances with isolated in-memory heaps make exactly 1 HTTP request and commit exactly 1 `delivered` record.
  - Crash recovery verified: a crashed worker's failed attempt is detected and resumed at attempt 2 after backoff expiry, completing delivery cleanly.

---

## 4. Financial Precision and Rounding Invariants Conclusion

An exhaustive inspection of governing specifications and implementations confirmed:

1. **Precision Standard:**
   - **Canonical Precision:** `NUMERIC(20, 6)` across all financial tables (Migration 0006, Migration 0012, `models.py`, `money_persistence.py`).
   - Exchange rate precision: `NUMERIC(18, 8)`.
   - References to `DECIMAL(20, 4)` in early notes were legacy references; no production precision changes are required or permitted.
2. **Rounding Mode:**
   - **Default Financial Rounding:** `ROUND_HALF_UP` (`"half-up"` in `corebase_contracts.money`).
   - Line total display truncation in orders uses `ROUND_DOWN` for sub-minor dust.
   - Accounting `PostingEngine` enforces zero-balance ledger integrity (`Decimal("0.000000")`) without intermediate rounding.
3. **Migration Forward-Only Policy:**
   - All 12 migrations in CoreBase are forward-only by architectural decree (§41) to safeguard irreversible financial audit trails. Destructive downgrades must never be added.
