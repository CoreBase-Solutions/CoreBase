# CoreBase — Phase 1 Implementation Ledger

**Status:** COMPLETE — READY FOR REVIEW (final validation 2026-09-20).
**Owner:** Principal Architect — Phase 1 recovery sessions 2026-09-19/20.
**Authority:** This ledger is a handoff aid. The repository (filesystem + git) is authoritative.
**Continues:** [PYTHON_MIGRATION.md](PYTHON_MIGRATION.md) (Phase 0 ledger — historical, unmodified).

---

## 1. Repository recovery (verified 2026-09-19)

- Git history: 4 commits on `main`; `HEAD = origin/main = 0398298`
  "Complete Phase 0 Python-first platform foundation" (Phase 0 verified-complete baseline).
- Working tree clean (no modified/untracked files; only ignored tool caches).
- **Phase 1 implementation: NOT STARTED** — confirmed by repository evidence:
  - `docs/migration/PYTHON_MIGRATION.md` §10/§11 records "no Phase 1 work started",
    "Phase 1 implementation: NOT STARTED (contracts only, per §33/§21)".
  - Every "Phase 1" occurrence in the tree is prospective (roadmap §30, ADRs, deferred
    invariants, contract docstrings). No runtime code, migrations, or ledger existed.
- Previous session's PostgreSQL 16.x + psycopg smoke evidence (per master-prompt §2):
  treated as infrastructure feasibility only — **not** final RLS acceptance (§52).
- Interruption-damage audit: no half-written files, no duplicate/abandoned artifacts,
  no temporary scripts found (untracked-file scan + cache inspection 2026-09-19).
  Ignored caches (`__pycache__`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`,
  `.hypothesis`, `.turbo`) are Phase 0 tooling byproducts — retained.

## 2. Phase 1 work-unit classification (§7)

| Unit | State at recovery | Disposition |
|---|---|---|
| Technical identity | CoreBase throughout (Phase 0 baseline naming; canonical pre-commit per ADR-0018) | KEEP — canonical from birth |
| Tenancy (tenants, org/company/branch; company = fiscal boundary) | NOT STARTED | IMPLEMENT |
| Users / sessions / MFA-ready authn | NOT STARTED | IMPLEMENT |
| RBAC + PolicyService (deny-by-default choke point) | NOT STARTED | IMPLEMENT |
| AuditService (append-only, hash chain) | NOT STARTED | IMPLEMENT |
| Module registry / lifecycle + permission consent (INV-13) | NOT STARTED | IMPLEMENT |
| Event bus + transactional outbox | NOT STARTED | IMPLEMENT |
| Scheduler / jobs (TaskQueue port, in-process default) | NOT STARTED | IMPLEMENT |
| Approvals primitive (API-level) | NOT STARTED | IMPLEMENT |
| File / storage foundation (tenant-scoped) | NOT STARTED | IMPLEMENT |
| Settings / feature flags | NOT STARTED | IMPLEMENT |
| API skeleton + OpenAPI (FastAPI) | NOT STARTED | IMPLEMENT |
| Web shell (login, nav, user mgmt — minimal) | NOT STARTED | IMPLEMENT (minimal) |
| Alembic migrations + RLS for tenant-owned tables | NOT STARTED | IMPLEMENT |
| Real-PG cross-tenant attack suite (EXIT GATE 1) | NOT STARTED | RUN on real PostgreSQL |
| Reference module install/enable/disable + consent e2e (EXIT GATE 2) | NOT STARTED | IMPLEMENT + RUN |
| Approvals demonstrated through API (EXIT GATE 3) | NOT STARTED | IMPLEMENT + RUN |
| Unknown Industry Test (fixture pack, ADR-0014 §27) | NOT STARTED | IMPLEMENT + RUN |
| INV-03/INV-08 promotion (RLS, audit interceptor) in invariant suite | DEFERRED_BY_ARCHITECTURE (Phase 0) | PROMOTE with real proofs when machinery lands |

Phase 0 contracts (8 packages + tooling): VERIFIED COMPLETE (Phase 0 ledger §9) — preserved, not regenerated.

## 3. Technical-identity classification (ADR-0018)

Every technical surface carries the canonical CoreBase identity; the full
database/security trust chain is consistent before first commit (no data, no external
consumers, no released artifacts — repository evidence §1).

| Category | Occurrences | Disposition |
|---|---|---|
| A — active technical namespace (Python packages, imports, fixtures) | `packages/python/corebase_*` (9 packages incl. `corebase_core`), `tooling/python` | CANONICAL — `corebase_*` |
| B — module/permission/audit namespaces | manifest module names `corebase.<segment>`, permission keys `corebase.<…>`, audit events `corebase.audit.*` | CANONICAL |
| C — environment/configuration identifier | `COREBASE_*` prefix, `.env.example`, settings defaults | CANONICAL |
| D — database identifiers (dev-only, no data ever created) | docker roles `corebase_app`/`corebase_migrator`, dev credential `corebase_dev`, db `corebase`, RLS GUC `corebase.tenant_id`, SECURITY DEFINER resolver `corebase_resolve_session`, volume/container names | CANONICAL — full trust chain consistent (docker init, migration chain 0001–0005, settings, harness, security tests) |
| E — Alembic/migration-history identifiers | chain 0001–0005, born under `corebase` | CANONICAL |
| F — API identifier | `CoreBase Platform Core API`, session cookie `corebase_session` | CANONICAL |
| G — test/fixture identifier | module names in Phase 0 tests (`corebase.crm`, …) | CANONICAL |
| H — current documentation | `README.md`, [ADR-0018](../adr/0018-corebase-technical-identity.md) | CANONICAL |
| I — historical ADR/documentation references | ADRs 0001–0017 body text; ARCHITECTURE.md v1.0 body; PYTHON_MIGRATION.md ledger | **KEEP — historically truthful** (ADR-0001 immutability; master-prompt §11) |
| J — Git history | commits `2b35504`, `ec4f450`, `65ba2ad`, `0398298` | **KEEP — never rewritten** |
| K — external compatibility surface | none exists (no released API/artifacts) | n/a |
| L — local filesystem/repository path | `C:/Users/Lenovo/Documents/CoreBase` | KEEP — manual follow-up (§13) |
| M — Git remote/repository name | `origin` URL | KEEP — manual follow-up (§13) |
| N — generated artifacts | `corebase.egg-info/` (gitignored build artifact; regenerated by editable installs) | IGNORED — excluded from package discovery |

## 4. Checkpoint log

### 2026-09-19 — session 1 (recovery + Phase 1 start)

- Repository recovered from evidence (§1); interruption-damage audit clean (§1).
- Phase 0 baseline preserved; Phase 1 confirmed not started (classification §2).
- Gate re-run on the recovered tree: pytest **153 passed**; ruff format 46 files clean;
  ruff check clean; mypy strict 46 files clean; boundary scan clean (via suite).
- Phase 1 platform core implementation started (units tracked in §5 below).

### 2026-09-19 — session 2 (platform core + gates + Windows async harness)

- Platform core implemented under `packages/python/corebase_core/` (single package,
  modular-monolith discipline): db (dual postures), settings, tenancy, identity (Argon2id
  + 256-bit session tokens), policy (deny-by-default choke point), audit (append-only,
  hash-chained), modules (lifecycle + consent), events (bus + transactional outbox), jobs
  (per-tenant claiming, SKIP LOCKED, authority re-derivation), approvals, storage
  (tenant-scoped local driver, path-traversal hardened), bootstrap (real provisioning
  path), feature/settings service.
- Migration chain (forward-only, §41): `0001_phase1_foundation` (13 tenant tables +
  audit_log, RLS ENABLED+FORCED, tenant predicate on `corebase.tenant_id` via
  NULLIF fail-closed, append-only audit trigger, DML-only grants for `corebase_app`),
  `0002_rls_hardening` (pgcrypto, tenants registry policy, SECURITY DEFINER
  `corebase_resolve_session`, platform bootstrap tenant), `0003_jobs_system_policy`
  (NULL-tenant system-jobs exemption, no grant widening).
- API surface (FastAPI, OpenAPI 3.1, 29 paths): auth, users, roles, modules,
  approvals, audit (+ chain verify), events, storage, settings/flags, tenancy,
  health. Web shell (Jinja2): login, nav, users, approvals, audit.
- Windows async/psycopg boundary (localized, portable): `pg_test_harness.run` executes
  one coroutine per fresh `SelectorEventLoop` via `asyncio.run(..., loop_factory=...)`
  and disposes cached engines *inside that loop*. No global loop-policy mutation, no
  engine reuse across loops; identical behavior on POSIX (selector is already default).
- Gate suites written and first green runs observed (gates 1/2/3).

### 2026-09-20 — session 3 (recovery, defect fixes, promotion, final validation)

- Forensic recovery from repository evidence (master directive STEP 1); no prior work
  discarded; every change below preserved in the working tree.
- **Real defect fixed — migration DSN override:** `run_migrations(url=…)` set an env
  var while `env.py` resolved the DSN via the `lru_cache`d `get_settings()`; in a
  combined session a second ephemeral cluster's migration run silently targeted the
  FIRST cluster's database (`relation "tenants" does not exists`). Override now
  travels per-invocation via `Config.attributes["corebase_migrator_url"]`
  (`env.py` honors it; env-var path preserved for CLI use).
- **Real defect fixed — fixture shadowing:** `test_rls_isolation.py` shadowed the
  conftest `pg_cluster`/`tenant_db`/`tenants` fixtures, booting a second cluster per
  module; now the shared session fixtures are used (one real cluster, all suites).
- Warnings eliminated: Alembic `path_separator` deprecation (runner INI); starlette
  deprecated `HTTP_422_UNPROCESSABLE_ENTITY`/`HTTP_413_REQUEST_ENTITY_TOO_LARGE`
  replaced with current constants. Final suite: **zero warnings**.
- **Dependency security fix:** pip-audit found 10 advisories in `starlette 0.52.1`
  (fix versions ≥1.3.1) while FastAPI 0.128.8 pinned `starlette<1.0.0`. Upgraded to
  `fastapi 0.141.1` + `starlette 1.6.0` (bounds `fastapi>=0.141,<0.142`); pip-audit
  now reports **no known vulnerabilities**; full suite re-run green on the new stack.
- mypy strict extended from 46 to **90 files** (Phase 1 additions validated; test
  permissiveness applied via pyproject override as intended, plus two real fixes:
  `TenantDatabaseSpec` Protocol for env-bound shims, unused `type: ignore` removed).
- `requirements.lock` regenerated from the validated environment (now includes the
  full Phase 1 runtime stack: SQLAlchemy/Alembic/psycopg/FastAPI/uvicorn/argon2/
  Jinja2 + `postgresql-binaries`); `postgresql-binaries` added to `[dev]` extras so
  the gate proofs are reproducible (suites skip openly without it — never a fake pass).
- **Invariant promotions with executable evidence:** INV-03 and INV-08 classified
  **ENFORCED** (registry + proof tests in `tooling/python/invariant_suite`);
  behavioral proofs run against real PostgreSQL in the gate suites, structural
  proofs (RLS/FORCE/append-only/grants in migration sources) run in the suite itself.
- Boundary checker extended to `corebase_core` (core discipline: INV-01/02/04/11/20
  all apply to the Phase 1 runtime; `pg_test_harness` whitelisted as white-box
  verification tooling only).

### 2026-09-20 — session 4 (independent verification, defect repair, F-gate regressions)

- Forensic recovery: F-01–F-13 independently re-verified against code; F-14 nested
  repository proven to contain ZERO unique work (HEAD = 0398298, clean tree, 6
  unreachable Zed "Checkpoint" commits all content-identical to 0398298) but
  relocation again failed with Windows `Permission denied` (external process lock —
  source left intact). F-14 remains MANUAL_ACTION_REQUIRED.
- **Broken inherited work repaired (suite was RED on arrival):** the pagination
  remediation used an invalid FastAPI dependency pattern (`Annotated[Page, Query()]`
  for a class dependency — route creation raised `FastAPIError` on every paginated
  endpoint); `api/routes/auth.py` used `text()` without importing it (every
  `/auth/me` and `/auth/logout` request 500-ed); two stale test expectations encoded
  pre-F-11 status semantics (decision-permission denial is 403, undeclared consent
  is 409). All repaired; suite restored to green before further work.
- **Real dependency defect found by new tests:** the web shell could not parse ANY
  form POST (`python-multipart` missing — `POST /login`, `/users-ui/create`,
  `/users-ui/*/assign-role` all failed at runtime). Added `python-multipart==0.0.32`
  (pyproject + requirements.lock).
- **F-02 canonical-order correction completed:** chained `occurred_at` is now
  captured AFTER the tenant advisory lock and made STRICTLY MONOTONIC per tenant
  (`next_chain_timestamp`: same-ms/backwards-clock advances to previous + 1ms).
  Previously `(occurred_at, id)` verification order could diverge from construction
  order (random uuid4 tiebreak on same-millisecond chained entries — the exact
  hazard the master directive warns about; e.g. bootstrap records two chained
  events in one transaction). Lock retained: deterministic DB-side key
  (`tenant_id.int & (2^63-1)`), transaction-scoped, per-tenant.
- **F-03 residual closed:** approval cancellation is now audited
  (`corebase.audit.approval_cancelled`, deliberately not hash-chained — it
  confers no authority).
- **New regression gates (suite 222 → 264, zero losses):**
  `test_audit_concurrency.py` (real-PG F-02: same-transaction bursts, 6-thread
  concurrent same-tenant chained writes, per-tenant lock independence,
  append-only after concurrency) and `test_security_gates.py` (F-01 mint/no-mint
  + web alternate route, F-03 provenance negatives, F-06 disabled tenant/user +
  uniform failure, F-07 storage 403/413/cross-tenant, F-08 settings read
  authority, F-12 bounded collections). Unit tests added for
  `next_chain_timestamp` + advisory-lock keys.
- Docker init aligned with the harness: explicit `NOBYPASSRLS` on `corebase_app`.

### 2026-09-21 — session 5 (post-crash recovery verification, no code changes)

- Session preceded by an abrupt host power loss; full forensic recovery performed
  per the master directive BEFORE any edit. No conflict markers, no zero-byte
  source files (only legitimate empty `__init__.py` markers), all Python
  compiles, no dependency/lockfile inconsistency, no nested-git or stash damage.
- Every F-01–F-14 fix independently re-verified against code + tests (not
  trusted from this ledger). Full suite re-run on the recovered tree:
  **264 passed, 0 failed, 0 skipped, 0 warnings** (incl. 65 real-PostgreSQL
  gate tests executed against an ephemeral cluster — none skipped).
- F-14 uniqueness proof strengthened: all six unreachable commits in the nested
  repository are Zed "Checkpoint" commits whose **trees are byte-identical to
  HEAD** (`git rev-parse <c>^{tree}` = `HEAD^{tree}` for all six); clean tree,
  zero stashes, single ref pair, single worktree, fresh-clone reflog → ZERO
  unique work. One non-destructive relocation attempt made (plain `mv`, no
  force, no retries) — failed again with Windows `Permission denied`; source
  intact, destination not created. Remains MANUAL_ACTION_REQUIRED (commit
  hygiene blocker only).
- Gates re-run after recovery: ruff format 95 files clean, ruff check clean,
  mypy strict 95 files, pip check clean, pip-audit no known vulnerabilities,
  OpenAPI 3.1.0 / 29 paths, Alembic single head (linear chain), `npx eslint .`
  clean, pattern-based secret scan clean (only ephemeral test-fixture passwords).
- **No code, config, migration, or test file was changed in this session** —
  pure verification; the working tree is exactly as the previous session left
  it (all prior work preserved).

### 2026-09-22 — session 7 (independent post-canonicalization QA — F-14 closure verified)

- Independent QA (new session, no prior conclusions trusted) verified the actual
  filesystem state: `C:/Users/Lenovo/Documents/CoreBase/CoreBase` does **not** exist;
  the external backup `C:/Users/Lenovo/Documents/CoreBase-nested-repo-backup-20260921`
  exists outside the authoritative root and was left untouched; no nested `.git`
  exists anywhere under the authoritative root; `.git/info/exclude` carries no
  temporary F-14 protection rule. **F-14 is CLOSED.**
- Session-5 entries above that state F-14 "Remains MANUAL_ACTION_REQUIRED" were
  accurate when written but are now superseded by this filesystem evidence —
  retained unmodified as historical log entries (prior session-6 note also
  records the nested repository untouched by canonicalization).
- Canonical identity scan: zero `MainLayer` occurrences outside
  `security_review_artifacts/` (3 forensic pre-canonicalization attack-campaign
  scripts, untracked, excluded from packaging/pytest/mypy/ruff scopes by design).

### 2026-09-21 — session 6 (Phase 1 hardening + pre-commit canonicalization)

- Migration chain extended with `0005_csrf_and_jobs_scope` (2026-09-21): CSRF
  hardening (POST-only logout) and jobs tenant scoping; single linear head.
- Security regression expansion: dual-credential matrix (Bearer/Cookie agreement,
  mismatch rejection), settings JSONB/scalar bounds (64 KiB), duplicate-submission
  conflict behavior, audit concurrency/tamper proofs, platform services coverage.
- Pre-commit canonicalization pass per ADR-0018: verified against committed HEAD
  (0398298) that every active technical surface — Python packages, imports,
  manifest/permission/audit namespaces, `COREBASE_*` env prefix, session cookie,
  API metadata, docker dev DB/container/volume names, package metadata — carries
  the `corebase` identity, and that the full database/security trust chain (roles
  `corebase_app`/`corebase_migrator`, dev credential `corebase_dev`, RLS GUC
  `corebase.tenant_id`, SECURITY DEFINER resolver `corebase_resolve_session`) is
  consistent across docker init, the migration chain, settings, harness, and
  security tests **before first commit**. Fresh zero→head real-PostgreSQL
  bootstrap re-run on the canonical identifiers.
- ADR-0018 finalized as the single canonical technical-identity ADR; the repository
  records one identity story (CoreBase) with no supersession chain.
- `security_review_artifacts/` and the external F-14 backup untouched.

## 5. Phase 1 unit checkpoints (appended as units complete)

| Unit | State | Evidence |
|---|---|---|
| Technical identity (CoreBase canonical) | COMPLETE | §3 classification + ADR-0018 |
| Tenancy (tenants/org/company/branch) | COMPLETE | `tenancy.py`, `/api/v1/organizations|companies|branches`, gate-1 RLS suite |
| Users/sessions/MFA-ready authn | COMPLETE | `identity.py`, `/api/v1/auth/*`, Argon2id + SHA-256 token hashes, gate-3 cookie test |
| RBAC + PolicyService (deny-by-default) | COMPLETE | `policy.py` + 10 unit tests; every route through `require_permission` |
| AuditService (append-only, hash chain) | COMPLETE | `audit.py` + 10 unit tests; grants+trigger in migration 0001; gates 2/3 chain re-verification |
| Module registry/lifecycle + consent | COMPLETE | `modules.py`, `/api/v1/modules/*`, gate 2 (6/6) |
| Event bus + transactional outbox | COMPLETE | `events.py` + 3 real-PG tests (atomicity, at-least-once, fail-closed worker) |
| Scheduler/jobs (TaskQueue port) | COMPLETE | `jobs.py` + 2 real-PG tests (retry, per-tenant re-derivation) + migration 0003 |
| Approvals primitive (API-level) | COMPLETE | `approvals.py`, `/api/v1/approvals/*`, gate 3 (8/8) |
| File/storage foundation (tenant-scoped) | COMPLETE | `storage.py` + 5 unit tests (isolation, traversal, policy gating) + API tests |
| Settings/feature flags | COMPLETE | `feature_settings.py` + real-PG roundtrip/isolation tests + API tests |
| API skeleton + OpenAPI | COMPLETE | FastAPI app; OpenAPI 3.1, 29 paths validated by generation |
| Web shell (minimal) | COMPLETE | Jinja2 routes (login/nav/users/approvals/audit); cookie auth proven in gate 3 |
| Alembic migrations + RLS | COMPLETE | 5-revision forward-only chain (0001–0005); single head; real-PG applied |
| Real-PG cross-tenant attack suite | COMPLETE | gate 1 (10/10) |
| Reference module lifecycle/consent e2e | COMPLETE | gate 2 (6/6) — unanticipated industry (widgetry) = Unknown Industry Test at Phase 1 |
| Approvals through API | COMPLETE | gate 3 (8/8) |
| Unknown Industry Test | COMPLETE | gate 2 subject + fixture-pack mechanism proof in invariant suite |
| INV-03/INV-08 promotion | COMPLETE | ENFORCED with executable proofs (2026-09-20) |
| Pricing/commercial entitlement | DEFERRED (by design) | §13/§31/§32 — no price/checkout code exists |

## 6. Exit gates

| Gate | Evidence | State |
|---|---|---|
| 1 — REAL cross-tenant PostgreSQL isolation suite | `tooling/python/pg_test_harness/tests/test_rls_isolation.py` — 10/10 passed (2026-09-20, PostgreSQL 16.14 wheel cluster) | **PASSED** |
| 2 — Reference module install/consent/enable/disable e2e | `tooling/python/pg_test_harness/tests/test_module_lifecycle.py` — 6/6 passed (2026-09-20) | **PASSED** |
| 3 — Approvals primitive demonstrated through API | `tooling/python/pg_test_harness/tests/test_approvals_api.py` — 8/8 passed (2026-09-20) | **PASSED** |

## 7. Validation evidence (final run 2026-09-20)

| Check | Result |
|---|---|
| Full pytest suite (unit + property + real PostgreSQL gates) | **264 passed, 0 failed, 0 skipped, 0 warnings** in ~30s (final verified 2026-09-20, session 4; superseded by the session-6 canonicalization validation below) |
| Suite breakdown | Phase 0 contracts 112, core unit 47, invariant+boundary 31, real-PG gates+services 74 |
| Ruff format | 183 files clean |
| Ruff lint | All checks passed |
| mypy strict | Success: no issues found in 95 source files |
| Alembic revisions | Single head — `0004_session_tenant_active` at the 2026-09-20 run; chain later extended to `0005_csrf_and_jobs_scope` (still single head, linear 0001→0005) |
| pip-audit | No known vulnerabilities (verified again in session 4, incl. python-multipart 0.0.32) |
| pip check | No broken requirements |
| Secret scan (pattern-based; gitleaks not installed locally) | No secrets found; only ephemeral `secrets.token_hex` test password |
| OpenAPI | 3.1.0, 29 paths, generated without error |
| Node tooling (retained TS, `npx eslint .`) | Clean |
| Unknown Industry Test | PASSED (fixture pack mechanism + gate 2 lifecycle) |
| Architecture boundary scan (incl. corebase_core) | 0 violations |

### Known limitations / deferred (honest classification)

- Gate suites require `postgresql-binaries` (dev extra); without it they **skip
  openly** — CI on ubuntu-latest installs it via requirements.lock, so CI runs the
  real gates.
- gitleaks is enforced in CI (`gitleaks-action@v2`) but is not installed in this
  local environment; the local scan was a pattern-based equivalent.
- `jobs.py` worker loop (`run_due_once`) is invoked explicitly by tests; the
  always-on worker task lands with the API process run mode (Phase 1 API wiring
  exists; long-running daemon packaging is Phase 2+ operational work).
- Money persistence mapping is NUMERIC(20,6) per contract docs; ledger tables
  themselves are Phase 7 (INV-18 remains DEFERRED_BY_ARCHITECTURE, correctly).
- README "designed for Azerbaijan first" positioning line is a commercial/docs
  decision OUTSIDE Phase 1 scope — flagged for the publisher, not changed in code.
- Repository folder/remote still named `CoreBase` externally (§13 manual follow-up).
