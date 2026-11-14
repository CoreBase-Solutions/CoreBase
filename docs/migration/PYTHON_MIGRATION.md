# CoreBase — Python Migration Ledger

**Status:** PHASE 0 FINAL ACCEPTANCE PASSED — READY TO COMMIT (final acceptance + safe cleanup session 3, 2026-09-18).
**Owner:** Principal Architect / Migration sessions 2026-09-18.
**Authority:** This ledger is a handoff aid. The repository (filesystem + git) is authoritative.

---

## 1. Repository recovery (verified 2026-09-18, all sessions)

- Git history: 3 commits on `main` (`2b35504` init → `ec4f450` architecture blueprint → `65ba2ad` "Approve CoreBase Architecture v1.0").
- **All Phase 0 implementation is UNTRACKED** (entire `packages/`, `tooling/`, root configs). No commit, no lockfile, no CI history existed for it.
- No Python project files, no migration ledger, no `docs/migration/` existed before this migration.
- Session 3 re-verified: `git diff` empty (no tracked-file modifications before this pass), HEAD contains only README + ARCHITECTURE + ADR-0001..0016. The whole Phase 0 tree is untracked work — untracked ≠ disposable; every path was treated as load-bearing.

## 2. Architecture / ADR status (read in full)

- `docs/ARCHITECTURE.md` v1.0 APPROVED — §4.2 originally retained TypeScript/NestJS; §4.3 rejected Python (Django/Frappe) for weak typing; §4.4 codifies re-evaluation triggers; §33 defines Phase 0 scope.
- ADR-0001 (process), 0002 (stack), 0003 (RLS tenancy), 0004 (modules), 0005 (events/outbox), 0006 (REST), 0007 (tiers/precedence), 0008 (company fiscal), 0009 (capability registry), 0010 (AI contracts), 0011 (AI risk classes), 0012 (approvals), 0013 (localization framework), 0014 (industry framework), 0015 (invariant suite), 0016 (marketplace) — all Accepted 2026-09-17.
- **Python-first was NOT a recorded decision** in the accepted set. ADR-0002 must be superseded via ADR governance, not silently. → ADR-0017 created by this migration (Proposed at creation — **Accepted 2026-09-18, see §5**; supersedes ADR-0002 **for server-side only**).

## 3. Pre-migration baseline (TypeScript), established 2026-09-18

Environment: Windows, Node v24.19.0, Python 3.13.1 / 3.11.9, no pnpm/uv preinstalled. Commands run via `npx pnpm@9.12.3`.

| Command | Result |
|---|---|
| `pnpm install` | OK (91 pkgs; created `pnpm-lock.yaml` — none existed before) |
| `turbo run typecheck` (all 11) | **FAIL** — 7 stub packages lack `tsconfig.json`/`src` entirely |
| typecheck of the 4 implemented packages | PASS **after repairs below**; originally FAIL (broken tsconfigs + real TS errors) |
| vitest (installed by this session; was absent) | 34 tests pass after repairs; `packages/contracts` has **zero tests** |
| `turbo run build/lint` | never attempted by previous sessions (no lockfile ⇒ never executed) |
| `boundary:check` | **broken**: references `tooling/boundary-checker/src/cli.ts` which does not exist |
| CI | none (`.github/workflows` empty) |

### Baseline repairs (category F — defective work, repaired not removed)

1. Five package tsconfigs had `"extends"` **inside** `compilerOptions` (invalid) → moved to top level.
2. `packages/manifest/src/validate.ts` — `m.name` on a string in Kahn loop (never compiled).
3. `packages/manifest/src/schema.ts` — `EventNameLike` used before declaration (would crash at runtime).
4. `packages/manifest/src/validate.ts` — `DependencyEdge.range` vs declared `versionRange` mismatch.
5. `packages/manifest/src/schema.ts` — module-name regex demanded ≥3 segments, contradicting ARCHITECTURE §8.3 examples (`corebase.core`, `corebase.inventory`) and all fixtures → relaxed to allow `corebase.crm`; permission-key regex required exactly 3 segments → `{2,}` per §13.2 dotted module names.
6. `packages/manifest/src/validate.ts` — `topologicalOrder` returned dependents-first; rewritten as dependencies-first Kahn (§8.4 "run migrations in dependency order").
7. `packages/capability-registry/src/index.ts` — registry id omitted tenant scope so per-tenant registrations collided (contradicting ADR-0009 per-tenant catalog) → scope included in identity; `get()` takes optional `tenantId`; `ManifestCapabilitySurface` now mirrors `contributes.events`.
8. `packages/capability-registry/test/registry.test.ts` — fixture was schema-invalid (`localization` inside `ui`) and asserted an impossible entry count → repaired to type-correct shape.

**Conclusion: the inherited TypeScript Phase 0 was never executable end-to-end.** Its *contract intent* (visible in source + tests) is sound and was the migration reference.

## 4. Migration equivalence matrix (FINAL, post-cleanup)

States: `NOT_ANALYZED / ANALYZED / PYTHON_IMPLEMENTING / PYTHON_IMPLEMENTED / TESTS_PORTED / VERIFIED_EQUIVALENT / OLD_IMPLEMENTATION_REMOVED / BLOCKED`

| TS component (now removed) | Responsibility / contract | Python replacement | Test evidence | Invariant/security evidence | Migration state | Old removal state |
|---|---|---|---|---|---|---|
| `packages/contracts/src/actor` | Actor model, TenantContext (§7.2, §13.2, INV-14) | `corebase_contracts/actor.py` | `tests/test_actor.py` | INV-14 context shape; fail-closed helper | VERIFIED_EQUIVALENT | REMOVED (session 3) |
| `packages/contracts/src/money` | Money VO, no floats (INV-09) | `corebase_contracts/money.py` | `tests/test_money.py` | INV-09: integer-only minor units; property tests | VERIFIED_EQUIVALENT (Python superset: adds `subtract_money`, `quantize_minor`) | REMOVED (session 3) |
| `packages/contracts/src/events` | Event envelope (ADR-0005 §17.2, INV-19) | `corebase_contracts/events.py` | `tests/test_events.py` | INV-19 idempotency semantics encoded | VERIFIED_EQUIVALENT | REMOVED (session 3) |
| `packages/manifest` | Manifest v2, tiers, DAG, conflicts (§8.3, ADR-0004/0007) | `corebase_manifest/` | `tests/` (schema, tiers, DAG, conflicts) | Tier direction = INV-01 direction; ADR-0007 precedence | VERIFIED_EQUIVALENT (cycle detection strengthened: iterative DFS) | REMOVED (session 3) |
| `packages/capability-registry` | Registry skeleton, discovery≠authz (ADR-0009) | `corebase_capability_registry/` | `tests/test_registry.py` | No `can()`/`check()` surface — discovery only (INV-21); per-tenant scoping preserved | VERIFIED_EQUIVALENT | REMOVED (session 3) |
| `packages/ai-contracts` | AIProviderPort, tools, risk classes, actor, audit (ADR-0010/0011) | `corebase_ai_contracts/` | `tests/` (risk, tools, audit, actor, provider port) | INV-05 (authz mandatory), INV-12 (CRITICAL analysis-only) | VERIFIED_EQUIVALENT | REMOVED (session 3) |
| `packages/automation-contracts` | Workflow/trigger/step/retry schemas (§16, ADR-0012) | `corebase_automation_contracts/` | `tests/test_automation.py` | INV-06 fields (declared authority), INV-19 (idempotency keys) | VERIFIED_EQUIVALENT | REMOVED (session 3) |
| `packages/localization-contracts` (stub, no source) | 13 localization ports (ADR-0013 §11.3) | `corebase_localization_contracts/` (all 13 ports + effective-dating) | `tests/test_localization.py` | Port surface = framework-first; no country data in core | PYTHON_IMPLEMENTED (Python strictly stronger) | REMOVED (session 3) |
| `packages/integration-contracts` (stub, no source) | Webhook + connector port schemas (§18.2) | `corebase_integration_contracts/` | `tests/test_integration.py` | Credential refs never plaintext (guard rejects PEM-shaped input); HMAC signing fields | PYTHON_IMPLEMENTED (Python strictly stronger) | REMOVED (session 3) |
| `packages/platform` (stub, no source) | Public seam re-exports (ADR-0004 §6.2) | `corebase_platform/` | `tests/test_platform.py` (surface completeness + seam purity) | Seam is contract-only, adds no behavior, no authz (God-Core prevention, INV-21); boundary rule bans core→seam imports | VERIFIED_EQUIVALENT | REMOVED (session 3) |
| `tooling/boundary-checker` (referenced, absent) | INV-01/02/04/11/20 enforcement | `tooling/python/boundary_check/` | negative + positive rule proofs in `tests/test_boundary_check.py`; clean-tree proof in invariant suite | INV-01, INV-02, INV-04, INV-11, INV-20 executable proofs (scanner verified to fire, not merely to pass) | VERIFIED_EQUIVALENT | REMOVED (session 3) |
| `tooling/invariant-registry` + `invariant-suite` (stubs, no source) | INV-01..22 registry + proofs (ADR-0015) | `tooling/python/invariant_suite/` | pytest per-invariant classification | ADR-0015 release gate | PYTHON_IMPLEMENTED | REMOVED (session 3) |

### Session 3 pre-deletion equivalence re-verification (per-component gate)

Each candidate was re-checked individually before deletion against the safe-deletion gate:
old responsibility understood ✓ · Python replacement exists ✓ · contract coverage ✓ (source-level spot-checks of money, events, actor, manifest validate/tiers, AI risk, automation workflow, localization ports, integration credential guard, capability-registry tenant scoping) · behavioral tests exist ✓ (153 Python + 34 TS green pre-removal) · tests pass ✓ · security semantics preserved ✓ · invariants satisfied ✓ (boundary scan 0 violations) · boundaries satisfied ✓ · **no remaining consumer** ✓ (verified by import scan: only peer-type imports among the removed implemented packages themselves; nothing in `packages/python`, `tooling/python`, CI, or docs depends on the removed TS packages) · ledger evidence accurate ✓ · Python replacement not semantically weaker ✓ (superset or equal in every checked pair).

## 5. Stack decision (ADR-0017, **Accepted 2026-09-18** — supersedes ADR-0002 server-side; ADR-0002 remains immutable history)

- Python 3.12+ server-side; **FastAPI + Pydantic v2 + SQLAlchemy 2.x + Alembic** for Phase 1+; **Pydantic v2 is the Zod analogue** — the single source of truth for Phase 0 contracts.
- Tooling: pytest, ruff (fmt+lint), mypy (strict), pip-audit, venv-first (uv optional).
- Frontend exception preserved: TS remains for the future SPA; root Node toolchain retained (trimmed, see §6).
- Session 4: ADR-0017 **Accepted** by the owner (2026-09-18) — the final human step from §10. From acceptance onward this ADR governs server-side/platform development; ADR-0002 remains historically accepted and unchanged.
- Session 3 ADR-0017 audit: **no blocking architectural defect found.** The stack is coherent with Architecture v1.0 §2/§3/§6/§8/§11–§17 and ADR-0003/0004/0005/0006/0007/0009/0010/0011/0012/0013/0015; ADR-0002's Python objection is neutralized by mypy-strict + Pydantic runtime validation at every boundary; PostgreSQL/RLS strategy unchanged; the frontend exception and TaskQueue port are preserved. ADR history remains intact: ADR-0002 stays Accepted-and-historically-accurate; ADR-0017 records the supersession per ADR-0001 governance (status change from Proposed to Accepted is the owner's human step).

## 6. Final artifact classification (post-cleanup repository)

| Artifact | Class | Disposition |
|---|---|---|
| `packages/python/**` (8 contract packages + tests) | Python Phase 0 implementation | KEPT — the sole server-side implementation |
| `tooling/python/boundary_check`, `tooling/python/invariant_suite` | Python architecture tooling | KEPT — INV-01/02/04/11/20 + INV-01..22 proofs |
| `package.json`, `pnpm-workspace.yaml`, `turbo.json`, `tsconfig.base.json`, `eslint.config.js`, `.prettierrc.json`, `tooling/eslint-config` | E — justified non-backend tooling | RETAINED and REPAIRED (see below): ADR-0002 frontend path (React SPA) remains accepted; Node tooling stays until a future ADR retires it. Zero backend TypeScript exists after cleanup. |
| `docs/adr/0002-technology-stack.md` | A — historical ADR | KEPT — immutable per ADR-0001; superseded server-side by ADR-0017, never rewritten |
| `docker/`, `docker-compose.yml`, `.env.example` | Phase 0 dev foundation | KEPT — static-validated (§9) |
| `.github/workflows/ci.yml` | CI | KEPT and UPDATED for the post-cleanup tree |
| Root `.gitignore`, `.gitattributes`, `.editorconfig`, `pyproject.toml`, `requirements.lock` | Repo hygiene / Python tooling | KEPT (`.gitignore` extended for `.hypothesis/`, `*.egg-info/`) |
| `pnpm-lock.yaml` | Node lockfile | REGENERATED to match the trimmed retained toolchain |
| All removed TS packages (see §4) | C — verified obsolete backend implementation | REMOVED after per-component safe-deletion gate |
| `packages/contracts/dist/**`, `packages/manifest/dist/**`, `**/.turbo/**` | D — accidental leftovers (regenerable build outputs of removed packages) | REMOVED with their packages |

### Session 3 retained-toolchain repairs (category F defects, repaired not removed)

1. `tooling/eslint-config` declared **no dependencies** — `eslint .` crashed with `Cannot find package 'typescript-eslint'` (consistent with ledger §3: lint was never executed before). Dependencies declared (`@eslint/js` 9.17.0, `typescript-eslint` 8.18.1) and hoisted to the root manifest.
2. Root `package.json` referenced removed tooling (`boundary:check` → `tooling/boundary-checker/src/cli.ts`, `turbo run build/lint/typecheck/test` over deleted packages, vitest with no remaining tests). Scripts trimmed to the working gates (`lint`, `format`, `format:check`); `type: module` added.
3. Shared ESLint config did not ignore `.venv` — linting produced 12 false errors inside Python virtualenv site-packages. Ignores added (`.venv`, `__pycache__`).
4. `.github/workflows/ci.yml` `node-legacy` job filtered on deleted packages → rewritten to lint the retained tooling; the impossible `tsc` step (zero TS sources remain → TS18003) removed.
5. `.gitignore` did not exclude `.hypothesis/` and `corebase.egg-info/` (regenerable artifacts polluting `git status`) → ignored, not deleted.

## 7. Invariant classification (INV-01..22 — honest, Architecture-defined)

Classifications are owned by `tooling/python/invariant_suite/registry.py` and were **not** changed in session 3 (no inflation, no deflation):

- **ENFORCED (executable proofs, 11):** INV-01, INV-02, INV-04, INV-05, INV-09, INV-11, INV-12, INV-14, INV-19, INV-20, INV-22.
- **STRUCTURALLY_SCAFFOLDED (3):** INV-06 (declared-authority actor + idempotency keys; policy re-check is a Phase 1+ host duty), INV-13 (namespaced permission keys; consent flow is Phase 1), INV-21 (zero authorization implementations in Phase 0 — the correct state; registry exposes no `can()`/`check()`).
- **DEFERRED_BY_ARCHITECTURE (8):** INV-03 (RLS machinery is Phase 1 per §30; Phase 0 Docker role posture already correct), INV-07 (first country pack Phase 6+), INV-08 (audit interceptor Phase 1), INV-10 (golden flows Phase 2+), INV-15 (no endpoints exist), INV-16 (Studio is later), INV-17 (posting engines Phase 7), INV-18 (ledger tables Phase 7).

Deferred invariants are **not failures** — the machinery they govern does not exist yet, and nothing in Phase 0 can violate them.

## 8. Checkpoint log

### 2026-09-18 — session 1

- Repository recovered; architecture + 16 ADRs read in full.
- TS baseline established (see §3): repaired to typecheck-clean, 34/34 tests green.
- ADR-0017 drafted (Python-first, supersedes ADR-0002 server-side; ADR-0002 preserved).
- Python workspace created; all Phase 0 contract packages ported/implemented with pytest suites.
- Boundary checker + invariant suite (INV-01..22) implemented in Python.
- Session ended before recording validation evidence (§9 below).

### 2026-09-18 — session 2 (recovery + completion)

**Recovery:** previous session's claims re-verified from repository state, not taken on trust.
Python gates re-run clean (see §9); TS baseline re-run: typecheck 6/6, vitest 34/34
(manifest 17, capability-registry 7, ai-contracts 10; `contracts` has zero tests — as documented).
All ledger equivalence claims spot-checked against TS sources (`contracts`, `manifest`,
`capability-registry`, `automation-contracts`); TS boundary-checker/invariant-stub absence confirmed.

**Defects found and repaired this session (all found by new negative tests):**

1. **INV-02 scanner case bug** — `scan_file` lowercased source but compared *mixed-case* markers, so markers like `AZN_VAT` could never fire. Fixed (marker lowercased before compare); negative test proves it fires now.
2. **INV-04 proof overclaim** — registry claimed enforcement the scanner did not implement. Added two real INV-04 rules to `boundary_check`: (a) deep imports into sibling core packages are banned (`from corebase_contracts.money import …` → violation; top-level sibling imports remain the sanctioned seam); (b) core packages may not import the `corebase_platform` seam (the seam is for future modules/packs; core consumes contracts directly). Proof text in `invariant_suite/registry.py` corrected to match — no overclaim remains.
3. **`corebase_platform` seam had zero direct tests** — added `tests/test_platform.py`: surface-completeness vs `corebase_contracts.__all__`, seam purity (no authz/runtime names — God-Core prevention), INV-21.
4. **Surface drift the new seam tests caught**: `CurrencyCode` and `quantize_minor` were missing from the seam though declared in `corebase_contracts.money.__all__`; `CurrencyCode` was additionally never re-exported by the `corebase_contracts` package `__init__`. Both completed; all surfaces now agree (money module ↔ contracts package ↔ platform seam).
5. **Scanner verification gap** — boundary rules had no negative tests (a green scan could have been vacuous). Added `boundary_check/tests/` proving every rule fires on offending input and stays silent on clean input, plus a clean-tree positive proof.

### 2026-09-18 — session 3 (final acceptance + safe cleanup)

- State re-recovered from git/filesystem (§1); ADR-0017 audited against Architecture v1.0 + ADR-0001..0016 — **no blocker** (§5).
- Pre-deletion equivalence re-verified per component (§4); safe-deletion gate applied individually.
- Removed: 8 obsolete TS backend packages + 3 obsolete TS tooling stubs + their regenerable build outputs (categories C/D). Retained: frontend-path Node tooling (E, repaired), historical ADR-0002 (A), all Python implementation.
- Retained-toolchain defects repaired (§6): ESLint deps, dead scripts, `.venv` ignore, CI job, `.gitignore`.
- Stale-reference audit (§11): fixed current-state references (docker-compose §42 → §33; boundary_check §263 → §3/§6.2; eslint-config comment now points at the Python boundary checker; `corebase_platform` docstring names the Python seam). ADR-0002/ADR-0004/ARCHITECTURE §6.2 references left untouched — historical/approved documents, accurate as history.
- Full post-cleanup re-validation executed (§9) — all gates green on the final tree.
- No git mutation performed (no add/commit/push/reset/clean). Docker runtime check impossible in this environment (no Docker CLI/daemon) — recorded as an environmental limitation, not a migration failure.

## 9. Validation evidence (FINAL, post-cleanup tree — session 3, all commands executed)

| Gate | Command | Result |
|---|---|---|
| Tests (unit + property) | `.venv/Scripts/python.exe -m pytest packages/python tooling/python` | **153 passed** |
| Format | `python -m ruff format --check packages/python tooling/python` | 46 files, clean |
| Lint | `python -m ruff check packages/python tooling/python` | All checks passed |
| Static typing | `python -m mypy` (strict, 46 files) | Success: no issues |
| Architecture boundaries | `boundary_check.scan_tree` (INV-01/02/04/11/20) | 0 violations |
| Invariant suite | `pytest tooling/python/invariant_suite` | 15 passed |
| Dependency audit | `python -m pip_audit --skip-editable -r requirements.lock` | No known vulnerabilities |
| Secret scan | pattern scan over Python/tooling/docker/CI/env/configs | Only hits: the integration guard test feeding a fake PEM header to `CredentialRef` (proves rejection — guard, not a secret) and the guard's own prefix list |
| Retained Node tooling lint | `pnpm exec eslint .` | 0 problems (after §6 repairs; previously crashed / false-errored on `.venv`) |
| Docker static validation | file review vs ADR-0003 | PASS — postgres:16-alpine, healthcheck, app role demoted (`NOSUPERUSER NOCREATEDB NOCREATEROLE`), migrator is the only bypass path, init script is idempotent, matches `.env.example` |
| Docker runtime validation | `docker compose up` | **NOT EXECUTABLE — Docker CLI not installed / daemon unavailable in this environment.** Environmental limitation only; does not invalidate the source-code migration. |

## 10. Remaining work / deferred (not Phase 0 blockers)

- ~~Human review + acceptance of ADR-0017~~ — **DONE (2026-09-18):** ADR-0017 status flipped Proposed → Accepted by owner approval; no Phase 1 work started.
- INV-03 (RLS), INV-08 (audit interceptor), INV-18 (ledger rules), cross-company flows (ADR-0008): deferred to Phase 1+ by architecture (§30) — not migration blockers.
- Docker runtime validation when a Docker environment is available (environmental limitation, §9).
- Prettier (`format:check`) flags 8 files, including **accepted ADRs 0011/0014 and ARCHITECTURE.md** — these are approved/immutable documents (ADR-0001) and were committed unformatted; mass-reformatting them is out of scope for a cleanup pass and Prettier is intentionally non-gating (not in CI).
- Phase 1 implementation: NOT STARTED (contracts only, per §33/§21).

## 11. Final checkpoint

The repository is in its final post-cleanup Phase 0 state: Python-first contracts with
executable invariant proofs, obsolete backend TypeScript removed under the per-component
safe-deletion gate, retained frontend-path tooling repaired and green, all gates re-run
on the final tree. **Ready for human review and commit.** Never re-add backend TypeScript
after ADR-0017 acceptance (now Accepted — see §5/§10).
