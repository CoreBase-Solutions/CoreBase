# CoreBase

A modular, multi-tenant, API-first, automation-first, AI-native ERP platform with a global architecture; Azerbaijan is the initial launch and localization market, with international expansion built in.

## Vision

CoreBase is designed as a **global Business Operating System**: capable of supporting virtually any industry through installable industry packs, any country through localization packs resolved per legal company, and AI/automation as governed platform capabilities — without modifying the Platform Core.

Design targets: security, simplicity, AI-native extensibility, automation-first operation, and universal industry/localization adaptability.

## Status

**In development:** Python platform and Business Foundation, CRM, Sales, Purchase,
Inventory, Helpdesk, Projects & Tasks, Accounting Core, Maintenance and Fleet. Each business module can be selected
independently or composed with others. Complete business interfaces, commercial
entitlements and several roadmap integrations remain unfinished.

- [Run locally, with or without Docker](docs/DEVELOPMENT.md)
- [First steps and the sample practice workspace](docs/GETTING-STARTED.md)
- [Independent-module composition decision](docs/adr/0027-independent-module-composition.md)
- [Implemented fixes and remaining release gaps](docs/REMEDIATION_STATUS.md)
- [Projects & Tasks scope and setup](packages/python/corebase_projects/README.md)
- [Two-developer setup and module assignments](docs/team/START_HERE.md)

- [Architecture v1.0 (approved 2026-09-17)](docs/ARCHITECTURE.md) — principles, invariants, extension model, AI/automation/localization frameworks, security, roadmap
- [Architecture Decision Records](docs/adr/) — ADRs 0001–0016 (Accepted, 2026-09-17); ADR-0017 (Python-first server-side, Accepted 2026-09-18); ADR-0019–0022 (foundation amendment, tenant-scoped integrity, Party model, executed phase numbering)
- [Python migration ledger](docs/migration/PYTHON_MIGRATION.md) — Phase 0 equivalence evidence and validation gates
- [Phase 1 implementation ledger](docs/migration/PHASE_1_LEDGER.md) — recovery, rename audit, and Phase 1 checkpoint evidence
- Phase 0 contracts, the Phase 1 platform core, the Phase 2 Business Foundation, and the business modules (Phase 3 CRM, Phase 4 Sales, Phase 5 Purchase, Phase 6 Inventory) live in `packages/python/` (Pydantic v2, SQLAlchemy 2 async); architecture boundaries and the invariant suite (INV-01…22) in `tooling/python/`

## Architecture at a glance

| Concern    | Approach                                                                                                             |
| ---------- | -------------------------------------------------------------------------------------------------------------------- |
| Shape      | Modular Python application; basic server-rendered web shell; full business UI pending                                |
| Tenancy    | Shared PostgreSQL + RLS, company-level fiscal resolution                                                             |
| Extensions | Six tiers, one module contract (business modules, industry packs, country packs, Studio customizations, marketplace) |
| AI         | Contracts-first (Phase 0), risk-classed autonomy, policy-checked, provider-neutral                                   |
| Automation | Events + outbox → approvals primitive → workflow/rules engines (incremental)                                         |

## Roadmap at a glance

| Phase | Scope                                                                                                                                      |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| 0     | Contracts & foundations: manifest v2, capability registry, AI/automation/localization/integration contracts, invariant suite — no features |
| 1     | Core platform: tenancy, auth, RBAC, audit, module system, approvals primitive                                                              |
| 2–6   | Business Foundation → CRM → Sales → Purchase → Inventory + Integration v1 (executed numbering per ADR-0022)                                |
| 7–8   | Finance/Invoicing + AZ localization pack → Accounting                                                                                      |
| 9–10  | Automation engine → AI foundation                                                                                                          |
| 11–13 | Signal → industry framework validation → Studio/marketplace (gated)                                                                        |

See the [Architecture](docs/ARCHITECTURE.md) for details, exit criteria per phase, and the Phase 0 non-goals (§33).

## Development

**Browser frontend:** [design implementation and preview instructions](apps/web/README.md).
Run `corepack pnpm dev:web`, then open
`http://127.0.0.1:5173/app/?preview=1` to explore the provided designs. A production
build is served by the Python app at `/app/`; Node is a build-time dependency only.

**Python (primary, server-side — ADR-0017):**

```bash
python -m venv .venv && . .venv/Scripts/activate   # POSIX: source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install -e . --no-deps
python -m pytest packages/python tooling/python     # tests (incl. invariant suite)
python -m ruff format --check packages/python tooling/python
python -m ruff check packages/python tooling/python
python -m mypy                                      # strict
```

**Node tooling (retained for the frontend path — ADR-0002/0017):**

```bash
pnpm install
pnpm lint        # ESLint over retained JS/TS tooling
```

**PostgreSQL (Phase 1 foundation):** `docker compose up postgres` — role separation per ADR-0003 (`corebase_app` has no BYPASSRLS; `corebase_migrator` is the only bypass path).

Docker is an optional development convenience. Native PostgreSQL is supported;
see [the setup guide](docs/DEVELOPMENT.md). Start the native server with
`python -m corebase_application.runtime`, which also handles the Windows event
loop required by the database driver. Deployment module selection uses
`COREBASE_MODULES=["sales","inventory"]`; tenant activation, permission consent
and role authorization remain separate checks. Activation does not enforce
commercial purchase or subscription entitlement.
