# CoreBase — Architecture

**Status:** v1.0 APPROVED — *supersedes DRAFT v0.1. Approved 2026-09-17; ADRs 0001–0016 accepted (§32). Next step: Phase 0 per §33 — nothing more.*
**Owner:** Principal Architect. Changes to the invariants (§3), principles (§2), or extension contracts (§8–§11) require a new ADR.

---

## 0. How to read this document

| If you want to know… | Read |
|---|---|
| What CoreBase is and is not | §1 |
| The rules that never bend | §2, §3 |
| What technology we use and why it stays | §4 |
| How the system is shaped | §5–§6 |
| How the platform extends (industries, countries, tenants, marketplace, AI) | §8–§11, §14–§16, §22 |
| How security, data, UX, testing work | §12–§13, §19–§23, §27 |
| What we build in which order | §30, §33 |
| What could kill this project | §31 |

Every major architectural claim in this document is deliberately bound to at least one of: a **boundary**, a **contract**, an **invariant**, a **test**, an **operational control**, or an **explicit future extension seam**. Claims that cannot be bound to one of these are out of scope by definition.

---

## 1. Product vision

### 1.1 Vision

CoreBase is a **global Business Operating System**: a modular, multi-tenant, API-first, automation-first, AI-native ERP-class platform, Azerbaijan-first but never Azerbaijan-locked, designed to support **virtually any legitimate industry or business model** through installable extensions — without modifying the Platform Core.

The long-term ambition is to compete at the highest modern standard in: security, simplicity, usability, AI integration, agentic AI, automation, extensibility, industry adaptability, international localization, tax/fiscal integration, integration capability, developer experience, reliability, auditability, and maintainability.

This vision constrains the **architecture**, not the **implementation schedule**. The implementation remains incremental, realistic for a small engineering team, and biased toward the simplest thing that preserves the seams (§18 of the vision charter: "global extensibility does NOT mean implementing the entire world in v1").

### 1.2 The Unknown Industry Test

The architecture is only correct if this holds: *when an industry or business model appears that the original architects never anticipated, it must be supportable through extensions, domain definitions, and packs — with zero modifications to the Platform Core.* §8–§10 exist to pass this test. It is validated at two levels: the industry-extension contract tests (§27) prove the *mechanism* in Phase 0–1, and Phase 11 proves the *full end-to-end validation* against mature platform capabilities — both before the first real industry pack ships (Phase 12+).

### 1.3 What CoreBase is (v1)

- A **Platform Core** providing tenancy, identity, authorization, events, automation primitives, AI contracts, audit, and integration plumbing — domain-neutral and small.
- **Standard business modules** (CRM, Sales, Purchase, Inventory, Finance, Accounting, …) installable per tenant.
- **Extension layers**: industry packs, country/localization packs, tenant customizations, and (later) marketplace extensions and AI capabilities — all following the same module contract.
- A **single deployable modular monolith** plus a web SPA, with explicit extraction seams.

### 1.4 What CoreBase deliberately is not (v1)

- Not microservices; not Kubernetes on day 1; not Kafka; not multiple databases.
- Not a marketplace with third-party runtime code execution.
- Not an AI product that writes to ledgers autonomously.
- Not a framework that requires dynamic plugins to function — first-party modules use the same contracts third parties eventually will.

---

## 2. Non-negotiable principles

Priority order for any conflict between goals:

> **CORRECTNESS → SECURITY → AUDITABILITY → RELIABILITY → AUTOMATION → AI → CONVENIENCE**

Operational rules derived from that ordering:

1. **Correctness before intelligence.** AI and automation must never compensate for — or silently mutate — incorrect accounting, inventory, payroll, tax, permission, or transactional models. Critical ledgers are deterministic, versioned business rules. AI may assist, detect, recommend, extract, explain, and orchestrate; it does not define financial truth.
2. **Security is existential — and proven, not claimed.** Controls are asserted by automated tests wherever possible. We never say "maximum security"; we enumerate controls and their proofs (§3, §23).
3. **Extension over modification.** Industries, countries, and tenant customizations are extension layers. Adding one never requires changing the Platform Core (INV-01, INV-02).
4. **Zero Re-Entry Principle.** No business datum should require manual re-entry when CoreBase already possesses it or can reliably derive it from authorized data. Quotation → Sales Order → Reservation → Delivery → Invoice → Accounting → Payment → Reconciliation → Tax Reporting is *one* continuous data flow, not nine typing exercises. Any flow requiring re-entry needs recorded justification in its design review.
5. **Simplicity Budget.** Every user-facing feature must justify the complexity it adds. Target: *maximum capability, minimum visible complexity*. A cashier, a doctor, a warehouse clerk, an accountant, a CEO, and an admin must not see the same ERP. This budget constrains the UI only — never accounting correctness or security.
6. **Provider neutrality.** AI models, storage, payments, notifications, and external systems sit behind ports. No hard dependency on OpenAI, Anthropic, Google, any bank, or any SaaS.
7. **Fail closed.** Missing tenant context, missing permission, missing configuration, unknown state → deny, never assume.
8. **Declarative first.** Wherever risk allows, behavior is data (manifests, rule definitions, capability metadata) — versionable, diffable, auditable — rather than code.
9. **Human approval where risk demands it.** Automation and AI create leverage; approvals are a platform primitive available at every risky step, not an afterthought.
10. **No premature distribution.** Modular monolith by default; extract a service only when a measured, articulable reason exists (§26).
11. **Auditability by default.** Business-critical state changes are auditable without opt-in from module authors (INV-08).
12. **Measure, don't claim.** Every architectural ambition maps to a test, a metric, or an operational control.

---

## 3. Architectural invariants

These are the load-bearing walls. Violating any of them requires a new ADR with explicit justification and a migration plan. Each invariant lists its **enforcement mechanism** (what makes violation hard) and its **proof** (how we demonstrate compliance continuously).

| ID | Invariant | Enforcement | Proof |
|---|---|---|---|
| INV-01 | The Platform Core contains no industry-specific logic. | Core packages are lint-banned from importing module/industry packages; core PR checklist | boundary linter in CI; core review checklist |
| INV-02 | The Platform Core contains no country-specific fiscal logic — no country names, tax rates, or government endpoints in core code. | CI scan of core packages; localization only via pack contracts (§11) | CI scan + each pack's contract tests |
| INV-03 | Tenant isolation never depends solely on application code: every tenant-owned row is RLS-protected and fail-closed. | Migration linter requires `tenant_id` + RLS for registered tenant tables; app role has no `BYPASSRLS` | automated cross-tenant attack suite in CI (§27) |
| INV-04 | Modules cannot access another module's private tables (no cross-schema FKs, no cross-schema SQL). | Boundary linter; schema ownership rules | boundary linter in CI |
| INV-05 | AI cannot bypass PolicyService. AI is an actor, never an administrator. | All AI actions execute only through the AI runtime, which calls PolicyService; AI has no direct DB credentials; only policy-checked tools are registered | policy tests proving an AI actor is denied undeclared actions |
| INV-06 | Automation cannot bypass PolicyService; automations execute with declared least-privilege authority, re-checked at each execution. | Automation host is the only execution path; rule definitions declare permissions | automation tests incl. revoked-permission case |
| INV-07 | Country integrations are never invented; they are implemented only from verified official documentation and authorized interfaces. | Pack review gate; required citation file (`docs/localization/<cc>/SOURCES.md`); feature-flagged rollout | review checklist + staged rollout records |
| INV-08 | Critical business state changes are auditable — every create/update/delete/approve/post/permission-change on business-critical resources produces an audit event. | Audit is a platform interceptor at the service layer; modules cannot opt out for registered critical resources | audit coverage tests |
| INV-09 | Money never uses floating-point arithmetic. | `NUMERIC(20,6)` + ISO currency in DB; Money value object in code; lint ban on float for monetary fields | property-based tests + lint |
| INV-10 | Existing business data is not manually re-entered (Zero Re-Entry) without recorded justification. | Document-chain design reviews; flows must derive, not re-ask | golden-flow E2E tests per module chain |
| INV-11 | External systems are accessed only through explicit adapters/contracts, never ad hoc network calls from business code. | Lint bans direct network egress outside adapter packages | boundary linter in CI |
| INV-12 | High-risk AI actions require policy and approval controls; CRITICAL-class AI operations are analysis/recommendation-only. | Risk classes enforced inside the AI runtime (§15); approvals are a platform primitive | policy + approval-flow tests |
| INV-13 | Extensions cannot silently escalate permissions; new/changed permissions require explicit tenant-admin consent at install or upgrade. | Install/upgrade consent flow with permission diff | consent-flow tests |
| INV-14 | Every tenant-owned data path carries tenant context end-to-end (HTTP → service → job → event → webhook → AI context). | `TenantContext` required by platform ports; jobs/events/AI re-resolve tenant and re-authorize | isolation tests + trace assertions |
| INV-15 | UI visibility is not authorization; every action is re-authorized server-side. | Server-side guards mandatory on all mutating endpoints | API authz matrix tests (positive + negative) |
| INV-16 | Dynamic customization (Studio / custom entities) cannot weaken security invariants: custom entities get RLS, declared permissions, and audited CRUD. | Studio runtime enforces the same primitives; metadata changes are approval-gated | Studio isolation tests |
| INV-17 | Deterministic business truth (ledgers, stock, payroll, tax) is computed by deterministic, versioned rules; AI output may only enter as validated drafts. | Posting engines are deterministic code; AI outputs are drafts until validated | property tests + posting tests |
| INV-18 | Financial and stock ledgers are append-only; corrections are new reversing entries, never edits. | `UPDATE`/`DELETE` revoked from the app role on ledger tables | ledger integrity tests |
| INV-19 | Event and automation processing is at-least-once and idempotent; consumers tolerate duplicates. | Outbox + idempotency keys; consumer contract rules | event-replay tests |
| INV-20 | No dynamic loading of untrusted runtime code — ever — to enable marketplace extensibility. | Registry validates signatures/provenance for third-party artifacts; declarative contributions preferred | supply-chain CI gates |
| INV-21 | Authorization and audit each have exactly one service choke point (PolicyService / AuditService); no parallel implementations. | Lint + DI graph review; no second authz library | choke-point tests |
| INV-22 | Fiscal rules are effective-dated and versioned; historical documents are never silently re-interpreted under new rules. | Versioned rule packs; documents snapshot the rules used | fiscal regression tests |

---

## 4. Technology stack review (v0.1 → v1.0)

### 4.1 Verdicts on existing decisions

| v0.1 choice | Verdict | Rationale |
|---|---|---|
| TypeScript 5 / Node 22 | **Retain** | Shared types across modules/UI/jobs remain the backbone of module contracts and the future SDK. |
| NestJS | **Retain** | DI, guards, interceptors map directly onto PolicyService/audit choke points and the module system. |
| PostgreSQL 16+ | **Retain** | RLS tenancy, transactional outbox, JSONB (dynamic domain), partitioning, LISTEN/NOTIFY. Still the single system satisfying all needs. |
| Drizzle + drizzle-kit | **Retain** | SQL-transparent, schema-per-module friendly. |
| React 18 + Vite SPA | **Retain** | API-first holds; shell stays generic with module-registered UI (§21). |
| pg-boss behind `TaskQueue` port | **Retain** | Same-transaction enqueue avoids dual-write bugs; port allows BullMQ/SQS later. |
| Modular monolith | **Retain** | Correct for team size; extraction seams preserved (§5.4, §26). |
| RLS shared-schema tenancy | **Retain & strengthen** | Now company-scoped authorization on top, plus a defined dedicated-DB escape hatch (§12). |
| Schema-per-module | **Retain** | With the boundary linting now codified as INV-04. |
| REST `/api/v1` + problem+json + OpenAPI-from-Zod | **Retain** | Now wrapped in the Integration Platform (§18). |
| Automation "Phase 8", AI "Phase 10" | **Change** | Contracts, boundaries, and security models move to Phase 0–1; *features* remain incremental. This re-sequencing is the core roadmap change (§30). |
| Localization as country-pack modules | **Retain & deepen** | Resolution moves from tenant level to **legal-company level**; framework formalized before any pack (§11). |

### 4.2 Stack (v1.0)

> **Superseded for server-side by [ADR-0017](adr/0017-python-first-server-side-platform.md) (Accepted 2026-09-18):** server-side/platform development is now **Python 3.12+ — Pydantic v2, FastAPI, SQLAlchemy 2.x + Alembic**. The server-side rows below are retained as v1.0 history; the frontend (React 18 + Vite, TypeScript) remains current. PostgreSQL/RLS tenancy is unchanged.

| Layer | Choice | Notes |
|---|---|---|
| Language/runtime | TypeScript 5 on Node.js 22 LTS | unchanged |
| API framework | NestJS | unchanged |
| Schema/validation contracts | Zod | single source of truth for API, events, manifests, AI tool schemas |
| Database | PostgreSQL 16+ | RLS, outbox, JSONB, partitions |
| DB access | Drizzle ORM + SQL migrations | per-module migration dirs |
| Jobs/queues | pg-boss behind `TaskQueue` port | swap-in ready |
| Cache/rate-limit | none day 1; Redis/Valkey at Phase 1.5+ | in-process limiting until multi-instance |
| Web UI | React 18 + Vite SPA, TanStack Router/Query, Tailwind, shadcn/ui | module-registered UI (§21) |
| AuthN | argon2id, WebAuthn/TOTP MFA, opaque hashed session cookies + CSRF | unchanged |
| Files | `StoragePort`: local disk (dev) / S3-compatible (prod) | unchanged |
| Observability | pino, OpenTelemetry, `/health` + `/ready` | unchanged |
| Testing | Vitest, Testcontainers Postgres, Supertest, Playwright | isolation + invariants suites added (§27) |
| Monorepo | pnpm workspaces + Turborepo, ESLint boundary rules, Renovate | unchanged |
| CI/CD | GitHub Actions → GHCR → Compose (day 1) → K8s (later) | unchanged |
| API docs | OpenAPI 3.1 from Zod, Scalar | unchanged |
| AI providers | `AIProviderPort` + per-provider adapters, config-selected | **new**: no SDK lock-in at the port boundary (§14) |

### 4.3 Rejected alternatives (standing record)

.NET/C# and Spring (duplicated types vs. UI, slower iteration for a small team); Python/Django or Frappe (dynamic typing weakens contracts across dozens of modules); Go (weak ERP/reporting ecosystem, no shared types with rich UI). Full reasoning in ADR-0002. These rejections are revisited only if a standing review trigger fires (§4.4).

### 4.4 Standing review triggers

The stack is re-evaluated in an ADR when any of these fire: (a) outbox/job throughput hits documented Postgres ceilings with partitioning already applied; (b) a second runtime is *required* by an extracted service for ≥6 months; (c) Postgres RLS blocks a contracted enterprise isolation requirement. Absent triggers, stability wins.

---

## 5. High-level architecture

### 5.1 Shape

One deployable API process (modular monolith) partitioned into **Platform Core** and **Business Modules**; one SPA (static); one PostgreSQL cluster; one object store. Extension tiers (§8.1) all use the same module contract.

### 5.2 Diagram

```mermaid
flowchart TB
    subgraph Clients
        SPA[CoreBase Web SPA]
        EXT[External systems<br/>web, mobile, banks, gov, e-commerce, ERP/CRM]
        SIG[CoreBase Signal]
        MKP[Future marketplace clients]
    end

    LB[TLS / reverse proxy / WAF]

    subgraph API["CoreBase API — modular monolith (single deployable)"]
        direction TB
        GW["HTTP layer /api/v1<br/>authn · rate limiting · idempotency · problem+json"]

        subgraph CORE["Platform Core (domain-neutral, small)"]
            TEN[Tenancy + org model]
            AUTHN[AuthN: sessions, keys, MFA]
            POL["PolicyService (single authz choke point)"]
            MODS[Extension/module registry + lifecycle]
            CAP["Capability registry<br/>(modules → AI/automation/UI metadata)"]
            EVT["Event bus + transactional outbox"]
            AUTO["Automation primitives:<br/>workflow host · rules · scheduler · approvals · tasks"]
            AIRT["AI runtime:<br/>provider port · context broker · policy · audit"]
            INTG["Integration platform:<br/>webhooks · connector ports · credential vault"]
            AUDIT[Audit log + hash chain]
            PLAT["Platform services: jobs · files · notifications ·<br/>settings · flags · i18n · storage · observability"]
        end

        subgraph BMODS["Extension tiers — installable per tenant"]
            BIZ[Business modules<br/>CRM · Sales · Purchase · Inventory · Finance · Accounting]
            IND[Industry packs]
            LOC[Country packs<br/>localization.az …]
            CUST[Tenant customizations / Studio entities]
        end
    end

    subgraph Data
        PG[("PostgreSQL 16<br/>RLS: tenant_id per row<br/>schema-per-module")]
        OBJ[("Object storage S3/MinIO")]
        RED[("Redis (optional, Phase 1.5+)")]
        LLM[("External AI providers<br/>via AIProviderPort")]
    end

    SPA --> LB
    EXT --> LB
    SIG --> LB
    LB --> GW
    GW --> CORE
    GW --> BMODS
    CORE <--> BMODS
    CORE --> PG
    BMODS --> PG
    CORE --> OBJ
    CORE -.-> RED
    AIRT -.-> LLM
```

### 5.3 Runtime topology

Day 1: two processes from the same image — `api` (HTTP) and `worker` (outbox dispatcher, jobs, automation host, AI workers) — so background load never blocks request handling and horizontal scaling starts by replicating either role. Both are stateless; Postgres is the coordination point.

### 5.4 Extraction seams (built now, paid later)

| Seam | Contract that survives extraction |
|---|---|
| CoreBase Signal | Platform event/API contracts only (§28) |
| AI runtime | `AIProviderPort` + capability registry + policy/audit events |
| Automation host | Event subscriptions + `TaskQueue` + approvals primitives |
| Reporting/analytics | Owned read models + event feed (§20) |
| Integration platform | Webhook/connector contracts (§18) |

Extraction is a deployment change, not a build change, because cross-module interaction already goes through service APIs, events, and persisted state — never shared memory beyond the process boundary.

---

## 6. Platform Core boundaries

### 6.1 What the Core provides

| Capability | Notes |
|---|---|
| Tenancy & org model | tenant/company/branch/department; company is the fiscal boundary (§12) |
| Identity & AuthN | users, sessions, API keys, service accounts, MFA |
| **PolicyService** | the single authorization choke point for humans, services, automation, integration, AI |
| Extension/module registry | manifests, dependency DAG, lifecycle, install state, consent (§8) |
| Capability registry | machine-readable metadata of what modules expose (§8.5) — consumed by AI, automation, integration, UI |
| Events | typed domain events, in-process bus + transactional outbox (§17) |
| Automation primitives | workflow host, rules, scheduler, timers, **approvals**, human tasks (§16) |
| AI runtime | provider port, context broker, tool registry, policy integration, AI audit (§14–§15) |
| Integration platform | webhooks, event subscriptions, connector ports, credential vault (§18) |
| Audit | append-only, hash-chained, partitioned (§24) |
| Platform services | jobs, files/storage, notifications, settings, flags, i18n, config, observability |

### 6.2 Hard boundaries

1. Modules import only `@corebase/platform` and other modules' `public-api.ts` (lint-enforced, INV-04/INV-21).
2. The Core **never imports module code**. Modules register into the Core via contracts (manifest + service interfaces); the Core dispatches to registered implementations. This one-directional dependency is what lets extensions evolve independently.
3. Modules own their PostgreSQL schema; cross-module reads go through owning services or events.
4. All authorization flows through PolicyService; all audit through AuditService (INV-21).

### 6.3 What is explicitly NOT in the Core

The "Not-Core list" — reviewed at every Core PR: business entities (contacts, orders, invoices, stock, accounts…), industry concepts (patients, menus, flight legs…), country data (tax rates, CoAs, gov endpoints…), AI prompts/features tied to a business domain, specific SaaS integrations, reporting logic over business data.

### 6.4 God-Core prevention ("core budget")

The Core is capped in spirit: any proposal to add a Core service must pass the admission test — *"Is this required by ≥2 independent modules, security-critical, or impossible to implement outside the Core without breaking an invariant?"* Everything else starts as a module. Each new Core service is a reviewable, ADR-trackable decision.

---

## 7. Universal/domain primitives strategy

### 7.1 Principles

- A primitive is promoted into the Core only if it provides **shared identity or transfer semantics** across ≥2 independent modules — e.g., a Party referenced by CRM, Sales, and Accounting.
- Everything else is **module-owned** until proof of cross-module demand accumulates. Promotion is an ADR with a migration plan.
- No "God Core": a primitive enters only with a minimal contract (fields + behaviors), not a maximal model.

### 7.2 Promoted into the Platform Core (minimal contracts)

| Primitive | Contract notes |
|---|---|
| Identity / Actor | user, service, AI, system — the subject of every policy check and audit event |
| Party (Organization / Person) | canonical counterparty identity with `external_ids` map; modules extend via owned detail tables |
| Document | business document semantics: type, number series, company scope, state machine, line structure, audit |
| Money / Currency | NUMERIC(20,6) + ISO 4217 code + rounding rules per currency — the Money value object (INV-09) |
| Measurement / Unit of Measure | quantity + unit conversion registry (needed by Inventory, Payroll, Logistics, etc.) |
| Attachment | file reference + ACL + metadata (builds on StoragePort) |
| Location / Address | minimal neutral shape; format/validation supplied by country packs (§11) |
| State machine / Task / Approval | document states, human tasks, approval workflows as platform primitives (§16) |
| Event | the domain event envelope (§17) |

### 7.3 Module-owned (promote only on evidence)

Product/Service/Item (catalog), Resource/Asset, Contract, Ledger/Transaction/Account, Stock, Schedule/Calendar (domain-specific), Invoice, Payment, Payroll — each of these has deep domain behavior that would bloat the Core and slow its stability. They expose *capabilities* (§8.5) so other modules, automation, and AI can use them without Core-level coupling.

### 7.4 Rule of thumb

> "If removing it from the Core would break a module that should not know about it, it is Core. If modules merely *share* it, it is a primitive contract. If only one module truly needs it, it is module-owned."

---

## 8. Module architecture & extension model

### 8.1 Extension tiers and taxonomy

| Tier | What it is | Owner | Trust level | Examples |
|---|---|---|---|---|
| **1. Platform Core** | Domain-neutral platform capabilities | CoreBase | First-party, reviewed | tenancy, PolicyService, events, AI runtime |
| **2. Standard Business Modules** | Cross-industry business domains | CoreBase | First-party | CRM, Sales, Purchase, Inventory, Finance, Accounting, HR, Projects |
| **3. Industry Packs** | Vertical models + workflows on top of tier 2 contracts | CoreBase first; marketplace later | Declared permissions, review gate | `corebase.industry.healthcare`, `corebase.industry.restaurant` |
| **4. Country / Localization Packs** | Fiscal, legal, e-document, format behavior per country | CoreBase first; certified partners later | Review gate + `SOURCES.md` citation (INV-07) | `corebase.localization.az`, `.de`, `.tr`, `.ae` |
| **5. Tenant Customizations** | Tenant-specific entities, fields, workflows, dashboards | The tenant | Studio-managed metadata (§10), no code | custom entity "Trucks", custom approval |
| **6. Marketplace Extensions** | Third-party packs, integrations, reports, automations | External developers | Signed artifacts, permission consent, sandbox review (§22) | connector to a niche platform |

Tier 3–6 all use the **same module contract** as tier 2. There is no second extension mechanism — this is what makes the Unknown Industry Test passable: an unanticipated industry is just a new tier-3 pack composed of tier-1/2 contracts.

### 8.2 Composition examples

- `Core + CRM + Finance + Inventory + Industry.Healthcare + Localization.DE`
- `Core + Manufacturing + Inventory + AI + Localization.JP`
- `Core + Retail + POS + Inventory + Localization.AZ + tenant custom workflow`

### 8.3 Module manifest (v2 — extension-aware)

The v0.1 manifest gains: pack classification, capability declarations, AI tools, automation triggers, and studio metadata:

```json
{
  "name": "corebase.industry.healthcare",
  "version": "1.0.0",
  "apiVersion": "^1.0.0",
  "tier": "industry-pack",
  "provides": { "industry": "healthcare" },
  "requires": {
    "corebase.core": "^1.0.0",
    "corebase.party": "^1.0.0",
    "corebase.inventory": ">=1.0.0 <2.0.0"
  },
  "conflicts": [{ "module": "corebase.industry.hotel", "reason": "competing front-desk workspaces" }],
  "permissions": [
    { "key": "healthcare.patient.view", "resource": "patient", "action": "read" },
    { "key": "healthcare.appointment.manage", "resource": "appointment", "action": "write" }
  ],
  "contributes": {
    "routes": "src/http",
    "migrations": "migrations",
    "entities": "src/entities.ts",
    "events": { "emits": ["healthcare.appointment.created"], "subscribes": ["inventory.stock.below_threshold"] },
    "tasks": "src/tasks",
    "automation": "src/automation.ts",
    "ai": { "capabilities": "src/ai/capabilities.ts", "tools": "src/ai/tools.ts" },
    "localization": "src/localization.ts",
    "settings": "src/settings.ts",
    "i18n": "i18n",
    "ui": { "workspaces": "src/ui/workspaces.ts", "navigation": "src/ui/nav.ts", "dashboards": "src/ui/dashboards.ts" }
  }
}
```

### 8.4 Lifecycle

`validate manifest → resolve dependency DAG (SemVer, reject cycles) → check tier compatibility & conflicts → permission diff → **tenant-admin consent on new/changed permissions (INV-13)** → run migrations in dependency order (transactional) → register routes/permissions/events/tasks/UI/AI tools/automation → mark installed → enable.`

- Disable: routes, tasks, subscribers, UI, AI tools, automations deactivated; **data retained**.
- Upgrade: additive first; breaking module-API changes require a new major version and a documented migration path. Data migrations are tenant-batched, resumable, and reversible-by-compensation where possible.
- Uninstall: explicit, guarded by data-retention checks; data export before deletion; extension-owned data is removed, core-referenced history is anonymized, never silently destroyed (data-ownership rule, §22).

### 8.5 Capability registry

Every module's manifest-consumed contributions are compiled into a **capability registry**: a machine-readable catalog of what the tenant's installed modules expose — entities, services, events, permissions, AI tools, automation triggers, UI workspaces, localization providers.

Consumers of the registry: **AI** (§14.4 — AI knows modules via metadata, never hardcoded), **automation** (§16 — rules can target any registered service), **integration platform** (§18 — webhooks can subscribe to any registered event), **UI shell** (§21 — navigation/workspaces render from registry), **Studio** (§10 — custom entities can reference registered primitives).

This registry is the mechanism that lets a *future, unanticipated* module expose AI-readable, automation-targetable, UI-visible functionality **without changing the AI platform, the automation engine, or the shell**.

### 8.6 Cross-cutting rules

- One PostgreSQL schema per module; no cross-schema FKs; reference by id + event (INV-04).
- Cross-module reads only through the owning module's published service interface.
- Each module declares its events with versioned Zod schemas; breaking payload changes are new event versions.

---

## 9. Industry Extension Framework

### 9.1 Design goal

Support any industry — including ones that do not exist yet — **without modifying the Platform Core**, and with industry packs remaining composable with standard business modules (the two composition examples in §8.2 are the acceptance shapes).

### 9.2 Mechanism

An industry pack is a tier-3 module that contributes, via the manifest:

1. **Entities** — industry-specific tables in its own schema (e.g., `healthcare.patient`), referencing core primitives (Party, Document) by id.
2. **Document types** — industry workflows expressed as typed documents using the core Document primitive's state-machine contract.
3. **Workflows/automations** — declared against registered events and services (§16).
4. **Workspaces & navigation** — industry UI registered into the shell (§21).
5. **AI capabilities & tools** — registered in the capability registry; the AI runtime picks them up with no platform change (§14).
6. **Reports/dashboards** — read-model registrations (§20).
7. **Optional service specializations** — e.g., a healthcare pack may implement the `StockValuationProvider` contract differently (batch/expiry) *only if the standard module published such a provider port*.

### 9.3 Composition rules with business modules

- Industry packs **depend on** standard modules' contracts; they never fork them. If an industry needs different behavior, the standard module must expose a provider port (like `TaxRuleProvider` in §11) — otherwise the requirement is a signal to evolve the standard module's contract via ADR.
- Multiple industry packs can coexist only if their workspaces/entities don't conflict; conflicts are declared in the manifest (`conflicts[]`) and validated at install time.
- Industry packs carry no country logic; fiscal behavior composes from country packs (§11.5 defines the intersection rules).

### 9.4 Graduation path

When ≥3 industry packs need the same capability, it is a candidate to (a) become part of a standard module contract or (b) be promoted to a core primitive (§7). Graduation is an ADR. This prevents both premature core bloat and N-pack copy-paste.

### 9.5 CoreBase Studio relationship

Industry packs may ship **Studio templates** (pre-defined custom entities, workflows, dashboards) that tenants can adopt and modify (§10). This gives industries a fast path without hardcoding, and gives Studio battle-tested content.

---

## 10. Dynamic Domain Platform (CoreBase Studio) — strategy

### 10.1 Decision

**Yes — CoreBase must eventually support a controlled Dynamic Domain Platform** allowing authorized administrators to define custom entities, fields, relations, forms, workflows, states, validations, permissions, automation triggers, reports, and dashboards without modifying CoreBase Core. **But Studio is NOT a Phase 0 deliverable.** Phase 0–1 establish only the *seams* Studio will plug into; Studio itself is a later phase (§30) after standard modules have stabilized the contracts it must reuse.

### 10.2 How dynamic domains stay safe (non-negotiables)

| Risk | Mitigation |
|---|---|
| Type safety | Custom entities are **metadata-compiled, not interpreted ad hoc**: definitions are validated (Zod), compiled to typed read/write services + Drizzle-compatible access, and versioned. Field types come from a closed set (text, number, money, date, enum, relation-to-registered-entity, attachment…). |
| Tenant isolation | Custom tables are created in the tenant's customization schema **with the same mandatory RLS policy as any registered table** (INV-16, INV-03). DDL executed by the platform's migrator role only — never by the Studio runtime itself. |
| Security | Custom entities declare permissions at creation; Studio cannot grant permissions the definer doesn't hold; all CRUD passes PolicyService; every metadata change is approval-gated and audited. |
| Performance | Custom-entity queries go through the same prepared/planned path; indexes are declarable; query budgets enforced; heavy scans pushed to read models (§20). |
| Upgradeability | Metadata is versioned; platform upgrades run a metadata-compatibility check; deprecated field types are migrated by platform tooling, not silently reinterpreted. |
| Auditability | Studio CRUD on metadata is audited; custom-entity data CRUD uses the standard audit interceptor (INV-08). |
| Extension safety | Custom entities can reference registered entities by relation; they cannot bypass PolicyService, cannot create cross-tenant references, cannot register raw SQL. |

### 10.3 Explicit boundary

Studio is for **tenant customization (tier 5)**. ISV/marketplace products (tier 6) are proper modules with signed artifacts — they must not ship as tenant-level Studio hacks. Conversely, tenants should not be forced into writing modules for what Studio metadata can express. The division of labor: *Studio = tenant's own variance; modules = distributable, versioned, signed packages.*

---

## 11. Global localization & fiscal framework

### 11.1 Principles

- Azerbaijan-first, never Azerbaijan-locked. Country behavior lives **only** in country packs (`corebase.localization.<cc>`); the Core contains zero country names, tax rates, or gov endpoints (INV-02).
- **Country integrations are never invented** (INV-07): implemented only from verified official documentation and authorized interfaces; each pack carries a `SOURCES.md` citing the official sources used; rollout is feature-flagged with compliance sign-off.
- Fiscal rules are **effective-dated and versioned**; documents snapshot the rules applied (INV-22). A rule change must never silently re-interpret history.

### 11.2 Multi-country resolution at the legal-company level

A tenant may own legal companies in multiple countries; fiscal behavior resolves per **company**, not per tenant:

```
Global Holding (tenant)
 ├─ AZ Company → corebase.localization.az profile
 ├─ DE Company → corebase.localization.de profile
 └─ AE Company → corebase.localization.ae profile
```

The tenant installs the union of country packs it needs (e.g., az + de + ae). Each company binds to exactly one primary country pack (plus optional secondary profiles for specific domains, e.g., a DE company with an AE free-zone branch scenario). User locale, currency display, and date formats remain **user-level preferences**; fiscal behavior is **company-level**. This separation is explicit and testable.

Consequence: cross-company documents (intra-group sales, intercompany loans) are first-class platform scenarios — documents carry source/target company and the fiscal engines of both sides must agree. Cross-company flows are designed when Finance/Accounting land (Phase 6–7) and tested as part of the fiscal framework.

### 11.3 Country pack contract (extension points)

A localization pack may provide, where applicable — all behind these ports, all optional per country:

| Port | Supplies |
|---|---|
| `TaxRuleProvider` | VAT/GST/sales tax rates & regimes, withholding rules, effective-dated |
| `ChartOfAccountsTemplate` | CoA structure + account mapping hints |
| `FiscalCalendarProvider` | fiscal periods, holidays, closing rules |
| `StatutoryReportProvider` | statutory report formats & generation |
| `EDocumentProvider` | e-invoicing / e-document formats & exchange |
| `GovReportingProvider` | government reporting interfaces |
| `DigitalSignatureProvider` | signature/certificate handling |
| `BankingProvider` | bank statement/account integration |
| `PaymentProvider` | country payment rails |
| `PayrollTaxProvider` | income tax, social contributions |
| `IdentityFormatProvider` | ID formats/validators |
| `AddressFormatProvider` | address shapes/validators |
| `LegalDocumentProvider` | legal document templates |
| `ComplianceRuleProvider` | country compliance checks |

### 11.4 Framework-first sequencing

**The framework (ports above + resolution + effective-dating + test harness) exists before the first pack ships.** The AZ pack (Phase 6) is the framework's first *consumer* and its validation. Adding country 2 (any country) must require **zero** Core changes and zero changes to pack 1 — this is the framework's acceptance test.

### 11.5 Country × industry intersection

Industry packs and country packs compose orthogonally: an industry pack models *what* the business does; the country pack models *how the state taxes/regulates it*. Where they intersect (e.g., healthcare e-prescription rules in DE), the **industry pack declares the domain hook and the country pack supplies the implementation**, or a small bridge module binds both — never by editing either pack's internals. Precedence rules are in §25.

---

## 12. Multi-tenancy, multi-company, multi-country

### 12.1 Tenancy model (retained from v0.1, strengthened)

Single shared PostgreSQL database, shared schemas, **hard row-level isolation via PostgreSQL RLS**:

- Every tenant-owned row carries `tenant_id uuid NOT NULL`; RLS enabled **and forced**; API connects as `corebase_app` (no `BYPASSRLS`); transactions open with `SET LOCAL app.tenant_id`; missing context → zero rows, **fail closed**.
- Tenant is always resolved from the authenticated principal, never from client input.
- Global platform tables (tenant registry, module catalog) live in `platform` schema, no RLS, managed only by platform services.

### 12.2 Full hierarchy

```
Tenant/Organization   (RLS boundary — absolute data wall)
 └─ Legal Company     (fiscal boundary: tax id, currency, country pack binding, books)
     └─ Branch        (operational location: POS, warehouse, clinic, site)
         └─ Department (organizational grouping for users/workflows)
 Users                (belong to the tenant; act through scoped role assignments)
```

- Tenant isolation is **database-enforced** (RLS). Company/branch/department scoping is **authorization-enforced** (PolicyService on top of RLS). A user may access multiple companies; another may be limited to one branch — both are ordinary role-assignment scopes, explicit and testable.
- Business rows carry `tenant_id` + `company_id` (+ optional `branch_id`); fiscal columns resolve against the company's country pack.

### 12.3 Enterprise isolation escape hatch (preserved, not built)

The tenant-context seam (`TenantContext` + connection factory) is the single place that would change for schema-per-tenant or database-per-tenant. Large enterprises get dedicated databases **later** as a deployment option, without touching module code (ADR-0003). Day 1: nothing is built for this; only the seam is kept clean and exercised by a contract test.

### 12.4 Scale expectations

Design targets: many tenants per database; hundreds of millions of rows in hot ledgers per large tenant (§26 covers partitioning, indexing, and read-model paths). No premature sharding; the escape hatches are RLS-compatible (partitions inherit tenant policy; dedicated DBs are a deployment variant).

---

## 13. Authentication & authorization

### 13.1 AuthN (retained)

- Email + password, **argon2id**, breached-password screening at signup/reset.
- **MFA-ready day 1**: TOTP + WebAuthn/passkeys; enforceable per role ("admins must have MFA"). Passkeys are the preferred second factor.
- Web sessions: opaque 256-bit token, hashed server-side, `HttpOnly; Secure; SameSite=Lax` cookie + CSRF token on state-changing requests; rotation on privilege change; per-device revocation.
- Machine auth: **scoped API keys** (prefix + SHA-256 hash; shown once; expire/rotate; every use audited) and **service accounts** with roles — same RBAC path.
- OAuth/OIDC: used **outbound** for third-party connectors (§18) and later **inbound** for enterprise SSO (SAML/OIDC via a dedicated identity-federation extension point — contract defined in Phase 1, implementation later).
- Brute-force defense: per-IP/per-account exponential lockout, progressive delays, tiered rate limits.

### 13.2 AuthZ — RBAC with scoped assignments (retained, extended for AI/automation)

- `Permission` = `module.resource.action`, declared by module manifests, seeded into the catalog.
- `Role` = named permission set (system + tenant-custom).
- `RoleAssignment` binds principal → role → **scope**: `tenant | company | branch | department`.
- `PolicyService.can(actor, permission, resource)` is the single choke point for HTTP guards, job handlers, event subscribers, webhooks, **automation executions (INV-06)**, and **AI tool calls (INV-05)**. There is no second path.
- Deny-by-default. Platform superuser is an ops concept, never a tenant role.
- **Company-context rule:** every request/job/event carries an explicit acting company context; cross-company reads require a permission that grants them explicitly. UI context switching is a *view* over permitted companies — never the authorization itself (INV-15).

### 13.3 Authorization test matrix

Every endpoint/tool/automation action ships with its authz matrix (role × scope × expectation, positive and negative). The matrix is generated from manifests and asserted in CI (§27). A change that alters an authz matrix without consent flow is a review blocker.

---

## 14. AI Platform

### 14.1 Positioning

AI is **architecture, not a feature** — but Phase 0 delivers **contracts, boundaries, and security models only** (§33). AI capability levels are adopted incrementally:

- **L1 Copilot** — read/analyze/explain within permissions.
- **L2 Assistant** — prepare actions, documents, analyses, reconciliations, workflows (drafts requiring human validation).
- **L3 Agent** — execute permitted multi-step workflows autonomously **within policies** (INV-05/06/12).

### 14.2 Components

| Component | Responsibility |
|---|---|
| `AIProviderPort` | LLM, embeddings, extraction behind adapters (OpenAI/Anthropic/Google/local — config-selected). No provider SDK types leak past the port. Provider outage/benchmark changes are adapter swaps. |
| Context Broker | Assembles task context **only from resources the AI actor is authorized to read**, via module services/read models. Tenant + company scoped. No raw-DB access, ever. |
| Tool Registry | The only path from AI to side effects. Tools are registered from module manifests/capability metadata, each declaring required permissions and risk class. |
| AI Runtime | Orchestrates provider calls + tool calls; enforces policy on every step; applies autonomy policy; writes AI audit records. |
| AI Audit | Provider, model, capability/tool, authorization decision, approval, correlation id, affected resources, tokens/cost, prompt/reference digest (for incident forensics) — see §15.4. |

### 14.3 Provider neutrality

Contracts are provider-agnostic; adapter selection is configuration; evaluation/benchmark harness is part of the AI test kit so providers can be compared without code changes. No tenant data leaves the boundary without tenant/provider data-processing consent configuration.

### 14.4 Capability discovery (no hardcoded module knowledge)

AI learns what exists **from the capability registry (§8.5)**: installed modules publish AI-readable capability descriptors (entities, tools, sample prompts, guardrails). A module installed later is AI-usable later, with zero AI-platform changes. Descriptors are versioned; the runtime validates them against the platform AI contract version.

### 14.5 Planned capability areas (future, incremental — none in Phase 0)

Document extraction, invoice understanding, reconciliation assistance, NL analytics (read-only over permitted read models), anomaly detection, forecasting, recommendations, procurement/inventory/CRM intelligence, business explanations, workflow/report generation, industry-specific AI, country/fiscal AI assistance, and **CoreBase Signal intelligence** (Signal exposes its own AI capabilities via the same registry — see §28).

---

## 15. AI security & governance

### 15.1 Actor model

AI is an **actor** (`type: "ai"`), never an administrator. It holds explicit, revocable, least-privilege role assignments; its identity appears in every authorization decision and audit event. Cross-tenant AI leakage is structurally prevented: context assembly is tenant-scoped at the broker, and every retrieval passes the same RLS + policy path as any read (INV-14).

### 15.2 Risk-based autonomy (enforced in the AI runtime)

| Risk class | Autonomy | Examples |
|---|---|---|
| **LOW** | AI may execute automatically; fully audited | draft text, categorization suggestions, read-only analysis |
| **MEDIUM** | AI executes inside explicit policies and thresholds (amount caps, state restrictions, rate limits) | prepare documents, draft emails, data enrichment within declared bounds |
| **HIGH** | AI prepares → **human approval** → execution (platform approvals primitive, §16.4) | posting journal entries, creating payments, master-data changes, workflow changes |
| **CRITICAL** | AI analyzes/recommends **only** — execution only via an explicitly designed secure workflow with layered approval | payments above thresholds, bank account changes, payroll, tax filing, ledger posting, destructive ops, permission/security changes |

Risk classes are declared per tool by the owning module and reviewed at install (INV-12/13); the runtime rejects undeclared or misclassified tools.

### 15.3 Threat model & controls (top of mind, tested where possible)

| Threat | Control |
|---|---|
| Prompt injection (incl. via documents/records) | Untrusted content is delimited & labeled in context; instruction extraction from data is treated as an attack: tool calls require explicit actor intent (user/policy), not text found in content; CRITICAL/HIGH actions always require the approval path regardless of instruction provenance |
| Malicious documents / poisoned retrieval | File scan + extraction sandbox; retrieved content is quoted evidence, never executed; provenance recorded |
| Tool abuse / excessive agency | Tool allow-lists per AI role; step budgets; rate limits; loop detection; dry-run mode for tools |
| Cross-tenant leakage | Tenant-scoped context broker; RLS on every retrieval; isolation tests include AI paths |
| Sensitive-data exposure | Field-level redaction in context assembly; PII minimization; tenant consent config for provider egress |
| Model/provider data leakage | Data-processing agreements per provider; region pinning where supported; option for self-hosted/local adapters |
| Model is wrong | Drafts until validated; provenance; evaluation harness; blast-radius caps; deterministic engines remain the source of truth (INV-17) |

### 15.4 AI audit record (minimum)

`actor (AI principal + on-behalf-of user where applicable) · provider · model · capability/tool · input digest · authorization decision · approval id (if any) · correlation id · affected resources · outcome · cost/tokens`. AI actions affecting business state are attributable end-to-end via correlation id into the standard audit trail.

### 15.5 What AI may never do (restating for emphasis)

Bypass PolicyService; write to ledgers as final authority; self-approve; modify its own permissions/tools; access data outside its assigned scopes; run with human-session credentials.

---

## 16. Automation & workflow platform

### 16.1 Zero Re-Entry as the driver

The automation platform is how the Zero Re-Entry Principle (§2.4) is realized: `Quotation → Sales Order → Inventory Reservation → Delivery → Invoice → Accounting → Payment → Reconciliation → Tax Reporting` must be data flowing through contracts, events, and workflows — not retyping. Every module design review must show its piece of this chain as derived, not re-entered (INV-10).

### 16.2 Layered capabilities (separated concerns, incremental delivery)

| Layer | Responsibility | When |
|---|---|---|
| Event infrastructure | typed events, in-process bus, transactional outbox (§17) | Phase 1 |
| Scheduler / timers | cron + delayed jobs via `TaskQueue` port | Phase 1 |
| Approvals | request/approve/reject/delegate with policy, escalation, audit — a **platform primitive** available to all modules | Phase 1 (primitive), UI later |
| Human tasks | task inbox over approvals and workflows | Phase 2+ as needed |
| Workflow/orchestration host | multi-step durable workflows with compensation, versioned definitions | contracts Phase 0–1; host Phase 7–8 |
| Rules engine | declarative trigger→condition→action rules | Phase 8 |
| AI actions | AI tools as automation action type, subject to §15 | after AI runtime (Phase 9+ per §30) |
| Integration actions | webhooks/connector calls as action types | with integration platform (Phase 5+) |

### 16.3 Execution model (non-negotiables)

Automations are: **permission-aware** (execute as declared least-privilege authority, re-checked through PolicyService at each step — INV-06), **tenant-aware** (context re-resolved per execution — INV-14), **idempotent** (INV-19), **auditable** (INV-08), **observable** (traces + metrics + execution history), **retry-safe** (at-least-once with dedup), **loop-protected** (event-chain depth/width budgets, cycle detection), **versionable** (definitions are data, versioned; history records the definition version used), **testable** (dry-run mode + deterministic replay of past events).

### 16.4 Human approval

Approvals are a platform primitive — used by Purchase (Phase 4), automation rules, and AI (HIGH/CRITICAL classes). An approval carries: requester, permission checked, payload snapshot, policy, approver requirements (who may approve, segregation-of-duties constraints), expiry, and full audit. Segregation of duties (requester ≠ approver) is enforceable per approval policy.

---

## 17. Event architecture

### 17.1 Backbone

Domain events are the integration substrate for modules, automation, webhooks, AI, Signal, and analytics:

- Services emit **typed events**; payload schemas are Zod, versioned with the event name; breaking changes = new version, deprecation window.
- Two delivery planes: **in-process bus** (same-transaction subscribers when synchronous consistency is wanted) and **transactional outbox** (event rows committed with the business change; dispatcher delivers with retries + dead-lettering).

### 17.2 Envelope

```json
{
  "id": "uuid", "name": "crm.deal.won", "version": 1,
  "tenant_id": "uuid", "company_id": "uuid",
  "occurred_at": "2026-09-17T10:00:00Z",
  "actor": { "type": "user|service|ai|system", "id": "uuid" },
  "correlation_id": "uuid",
  "payload": { }
}
```

### 17.3 Delivery semantics

At-least-once; consumers idempotent (INV-19). Ordering: per-aggregate ordering guaranteed via aggregate-id partitioning where needed; global ordering is explicitly **not** promised. Subscribers re-authorize (their own principal, least privilege) and re-resolve tenant on execution. Outbox lag, retry depth, and DLQ size are alertable metrics (§24).

### 17.4 External delivery

Event subscriptions (§18) expose the same envelope to customer systems with per-subscription filtering, signing, and delivery logging. Schema registry lives with the capability registry (§8.5).

---

## 18. API & Integration Platform

### 18.1 API conventions (retained from v0.1)

REST, path-versioned (`/api/v1`); additive-only within a version; problem+json (RFC 9457) with stable codes; cursor pagination; allow-listed filtering; optimistic locking; `Idempotency-Key` on POST/PATCH (24h); tiered rate limits; OpenAPI 3.1 generated from Zod (never drifts). AuthN: session cookie (web) or scoped API key / service token (Bearer); tenant always derived server-side.

### 18.2 Integration platform (new layer around the API)

| Capability | Design |
|---|---|
| Webhooks | tenant-registered endpoints; HMAC-SHA256 signing; retries w/ backoff; delivery log; secret rotation; replay from log |
| Event subscriptions | filtered event delivery over the outbox plane (§17.4) |
| Connector framework | `ConnectorPort` contract: config schema (Zod), credential refs (vault, never plaintext), permission declarations, health checks, rate-limit profile, test-connection, telemetry |
| Credential vaulting | encrypted at rest (envelope encryption); access only via connector runtime with audit |
| Integration health | per-connector status surfaced to tenant admins; failure alerting; circuit-breaking |
| Inbound identity | API keys/scopes now; OAuth/OIDC inbound federation later (§13.1) |
| API versioning & deprecation | documented lifecycle: announce → sunset header → removal at major version |
| Rate limits & abuse | tiered per key/user/IP; burst + sustained; abuse detection hooks |

### 18.3 Rules

- No CoreBase dependency on any specific external provider: every external system is reached through a connector/adapter contract (INV-11).
- Connectors declare permissions; their executions are audited with connector identity; a compromised connector is revocable in one place (key + scopes + subscription) with a documented incident runbook (§23.4).
- Hardware gateways (industry need, e.g., fiscal printers, POS terminals) integrate through connector contracts too — industry packs supply the connector, never core code.

---

## 19. Data architecture

### 19.1 Layout

- One PostgreSQL cluster; schemas: `platform` (global), `core` (tenancy/auth/rbac/audit/outbox), one schema per business module, plus a tenant-customization schema for Studio entities (§10).
- Business table standard shape: `id uuid PK`, `tenant_id uuid NOT NULL`, `company_id`/`branch_id` where meaningful, `created_at/updated_at/created_by/updated_by`; RLS enabled + forced; composite indexes led by `tenant_id`.
- Money: `NUMERIC(20,6)` + ISO currency code (INV-09). Timestamps: `timestamptz`, UTC stored, tz rendered at presentation. Booleans are booleans; enums are constrained types, never magic strings.
- Migrations: plain SQL via drizzle-kit, per-module directories, applied in module-dependency order inside transactions; forward-only in production.

### 19.2 Documents & ledgers

Business documents (quotes, orders, invoices…) implement the core Document primitive: number series per company, immutable after posting where business-required; **ledgers (accounting, stock) are append-only with reversing entries** (INV-18). Ledger tables are partition candidates from birth.

### 19.3 Files / documents architecture

`StoragePort` (local dev / S3-compatible prod) + `files` metadata table (sha256, size, mime, uploader, ACL, virus-scan status, retention class). Uploads: type/size allow-list, malware scan, per-tenant quota. Serving: short-lived signed URLs; direct browser access never sees raw object-store credentials. Documents attach to any business entity via the Attachment primitive (§7.2).

### 19.4 Effective-dated reference data

Tax rules, price lists, exchange rates, fiscal calendars, approval policies are effective-dated rows with version history — queries resolve "as of" the document date (INV-22). This is a platform convention, not a per-module decision.

---

## 20. Analytics & read-model strategy

### 20.1 Principles

Reporting requirements must not destroy module boundaries (a common ERP death spiral). The rule: **operational stores stay clean; analytics flows through declared read models and events.**

### 20.2 Layers (adopt incrementally; nothing heavy day 1)

| Layer | What | When |
|---|---|---|
| Operational reporting | per-module queries over own schema; owned list/report endpoints | from Phase 2 |
| Cross-module dashboards | **owned read models**: modules project their own data (or subscribe to events) into `analytics.*` tables owned by the projecting module; dashboards read only read models | Phase 5+ when needed |
| Materialized views / replicas | for heavy aggregates; replica for reporting reads | when measured need exists |
| Warehouse/lake export | event stream + scheduled exports via the integration platform — customers can move data out; we don't build a lakehouse early | contract only, later |
| AI analytics | read-only over permitted read models (never operational tables) | with AI runtime |

### 20.3 Rules

- No cross-module SQL joins in dashboards; a dashboard needing two modules' data consumes both modules' read models (or the projecting module subscribes to events).
- Read models are rebuildable from events + sources (proven by a rebuild test) — this is also the safety net for schema evolution.
- Every read model declares its owning module and freshness guarantee; stale reads are visible, not silent.

---

## 21. Adaptive UX architecture

### 21.1 Principles

The Simplicity Budget (§2.5) governs the UI: a cashier, doctor, warehouse clerk, accountant, CEO, and admin must not see the same complexity — *maximum capability, minimum visible complexity*, never trading away accounting correctness or security.

### 21.2 Mechanisms

- **Permission- and role-aware navigation**: the shell renders navigation/workspaces from the capability registry (§8.5), filtered by the user's effective permissions and role profiles. If you can't use it, you don't see it — but hiding is presentation only (INV-15).
- **Installed-module awareness**: uninstalling a module removes its surfaces automatically; no hardcoded menus.
- **Industry- and country-aware workspaces**: packs register workspace templates; a pharmacy sees a pharmacy workspace, not generic CRM screens.
- **Company/branch context switcher**: a global, permission-filtered context; every screen renders in the acting company context.
- **Progressive disclosure**: sensible defaults; advanced fields behind disclosure; power features in a command palette / search-first interface; keyboard productivity for heavy users.
- **Natural-language interaction**: AI surfaces (copilot entry points) as UX *additions* over the same authorized contracts — never a separate bypass UI.
- **Customizable dashboards**: per-role defaults, per-user customization via Studio-managed dashboard metadata (§10).
- **Responsive & accessible**: mobile-friendly workflows where appropriate; accessibility targets set as acceptance criteria per workspace (WCAG baseline in §27).

### 21.3 Architecture rule

The SPA stays generic: it renders registered workspaces, forms, and lists from manifests + capability metadata. Adding a module or pack must require **zero shell changes** — the shell never imports module code (module UIs are dynamically registered contract objects, compiled first-party like everything else in v1).

---

## 22. Marketplace & developer platform (contracts now, implementation later)

### 22.1 Positioning

Marketplace-ready ≠ marketplace now. Phase 0–1 define the **contracts** (module manifest, permission declarations, compatibility/`apiVersion` rules, event schemas); the marketplace itself is a later phase gated on §22.3's preconditions.

### 22.2 What third parties will build

Industry packs, integrations/connectors, reports/dashboards, automation packages, localization extensions, specialized modules.

### 22.3 Marketplace-readiness checklist (future gate)

| Area | Requirement before marketplace opens |
|---|---|
| SDK | typed SDK + templates generated from the module contract; docs; local test harness |
| Manifest & compatibility | `apiVersion` ranges, dependency resolution, conflict declaration, deprecation policy |
| Permissions & consent | install/upgrade permission diffs with explicit tenant-admin consent (INV-13) |
| Signing & provenance | signed artifacts, publisher identity, build provenance (SLSA-style attestation) |
| Security review | automated static review + manual review tier for sensitive permissions |
| Isolation | declarative-contributions-first; no untrusted runtime code execution (INV-20 stands — extensions ship as reviewed builds) |
| Lifecycle | install/enable/disable/upgrade/uninstall with data-ownership rules: extension data export before removal, anonymization of core-referenced history, tenant consent for deletions |
| Versioning | SemVer for modules and events; platform compatibility matrix; upgrade test harness |
| Revenue/licensing (optional later) | licensing service behind a platform port — not a Core feature |

### 22.4 Standing rule

No arbitrary untrusted runtime code execution is introduced merely to enable marketplace extensibility. If a future ADR proposes an in-process plugin runtime, it must prove sandboxing, resource limits, and permission enforcement equivalent to INV-01/03/04/05/13 — the burden of proof is on the proposer.

---

## 23. Security architecture

### 23.1 Framework mapping

Controls are organized against recognized references — **OWASP ASVS** (verification levels; CoreBase targets L2 coverage in the invariants/test suites), **OWASP API Security Top 10** (per-endpoint checklist in the authz matrix tests), zero-trust principles (explicit verification of every actor and data path, least privilege), secure SDLC (threat modeling per module, security review gates), and supply-chain integrity (§23.3). We do not claim certification; we claim measurable control coverage with test-backed proofs (§27).

### 23.2 Control catalog (extends v0.1 §12)

| Control | Design |
|---|---|
| Tenant isolation | RLS forced, non-owner app role, `SET LOCAL` per tx, fail-closed; cross-tenant attack suite (INV-03) |
| Company/branch authz | scoped role assignments; company-context rule (§13.2); authz matrix tests (INV-15) |
| Authentication | argon2id; MFA (TOTP + passkeys) with per-role enforcement; session hardening as §13.1 |
| CSRF / XSS / injection / SSRF | SameSite + CSRF tokens; React escaping + strict CSP; parameterized SQL only (lint ban); SSRF allow-lists in connector/URL-fetching code |
| File uploads | allow-lists, malware scan, signed URLs, quotas (§19.3) |
| Rate limiting / brute force / API abuse | tiered limits, lockouts, abuse hooks (§18.2) |
| Secrets | env/secret-manager injection; Zod-validated config; gitleaks in CI; rotation runbooks |
| Encryption | TLS 1.2+ everywhere; envelope encryption for connector credentials; standard crypto only |
| Backups / DR | managed Postgres PITR + nightly logical backups; RPO ≤ 15 min / RTO ≤ 4 h targets for v1; quarterly restore drills |
| Audit integrity | append-only, `UPDATE`/`DELETE` revoked; hash chain on security-sensitive events (§24) |
| Supply chain | lockfiles, Renovate, `pnpm audit`/Dependabot, minimal runtime deps, signed release artifacts; ADR track for a build provenance attestation |
| CI/CD security | least-privilege tokens, branch protection, isolated deployment credentials, no secrets in PR logs |
| Webhook/connector security | HMAC signing + rotation; credential vaulting; revocation runbook (§18.2) |
| AI security | §15 — actor model, autonomy classes, injection controls, audit |
| Admin privilege | platform-admin operations separated from tenant admin; break-glass procedure logged and time-boxed |
| Support/operator access | operator access is a distinct audited actor type with tenant-admin-granted, expiring, scoped grants — never silent side doors |
| Data export/deletion | tenant-initiated export via API; deletion runbook honoring retention law vs. erasure requests (privacy architecture below) |
| Privacy | PII inventory per schema; data classification; regional hosting option preserved as deployment seam; processor agreements for AI providers (§15.3) |
| Physical isolation | dedicated-DB escape hatch (§12.3) |

### 23.3 Supply-chain & dependency integrity

Lockfile-enforced installs; dependency allow-list review; automated vulnerability gating; release artifacts signed (contract in Phase 1, tooling finalized with ADR-0016); third-party extensions signed per §22.3.

### 23.4 Incident runbooks (minimum set)

Cross-tenant leak suspicion; leaked secret/key rotation; compromised connector/webhook; AI misbehavior (wrong tool execution); operator-access abuse. Each runbook: detection signal → containment → revocation → audit/forensics (correlation ids, AI digests) → disclosure policy.

### 23.5 Measurable security acceptance

The ambition level is defined by evidence: the tenant-isolation suite, authz matrices, invariant tests (§27), and CI security gates constitute the current control set. Expanding the set is an explicit decision (ADR), not a marketing statement.

---

## 24. Audit & observability

### 24.1 Audit log

Append-only `audit_events`, monthly partitions; record: tenant, actor (user/service/AI/system/connector/operator), action, resource type+id, before/after diff, IP/UA where applicable, correlation id, session/key id. `UPDATE`/`DELETE` revoked from app role. Hash chain (`prev_hash`) on security-sensitive events. Retention configurable per tenant class. **Audit query API** is permission-guarded (`audit.read` scoped by tenant/company) — audit is usable, not just present.

### 24.2 Observability

Structured JSON logs (tenant/correlation ids, PII-scrubbed); OpenTelemetry traces HTTP→service→DB→jobs; metrics for business operations (outbox lag, job failure rate, approval latency, AI tool denials, webhook delivery failures); `/health` + `/ready`; alerting on error rate, latency, outbox/DLQ lag, auth-failure spikes, RLS anomalies.

---

## 25. Compatibility & extension precedence rules

When layers overlap (industry × country × tenant customization × core defaults), behavior resolves deterministically:

1. **Security/authorization**: PolicyService is final. No layer can grant permissions beyond what its owner legitimately holds; the most restrictive applicable rule wins for access.
2. **Fiscal/legal behavior**: the **country pack** wins over industry-pack and module defaults (law beats industry practice). Conflict the pack cannot resolve → install-time error, not silent choice.
3. **Domain behavior**: **industry pack** wins over standard-module defaults (via the module's declared provider ports, §9.3) — never by patching module internals.
4. **Tenant customization** (Studio): may adjust *presentation, workflows, validations* over registered contracts; cannot override security behavior or fiscal/legal computation.
5. **Presentation**: tenant/user preferences win last (locale, theme, dashboard layout).

Precedence is **declared and inspectable**: the effective-configuration resolver produces an explainable composition report per tenant (`core X overridden by Y from pack Z`) shown to admins. Silent shadowing is a defect. Upgrade safety: changing an override's base behavior requires the pack/module to declare a compatibility range; upgrades run composition validation before activation.

---

## 26. Deployment & scaling strategy

### 26.1 Phases

- **Day 1**: single VM/small cluster; Docker Compose; `api` + `worker` from one image (§5.3); managed Postgres preferred; MinIO/S3; optional Redis. Zero-downtime via health-gated rolling restarts.
- **Growth**: read replicas for reporting; monthly partitions for hot ledgers/audit/outbox; Redis-backed rate limiting/cache when multi-instance; horizontal scale of api/worker replicas independently.
- **Large enterprise options** (demand-driven): dedicated database per tenant (seam exists, §12.3); regional deployments (data-residency seam = tenant→region assignment, decided later via ADR).
- **Later**: Kubernetes if/when ops complexity justifies it — the artifact is a container from day 1, so this stays a deployment change.

### 26.2 Extraction candidates (when justified, in order of likelihood)

1. CoreBase Signal (independent product boundary — §28)
2. AI/ETL workers (bursty, provider-bound)
3. Reporting/analytics (heavy scans away from OLTP)
4. Integration/dispatcher workers (webhook fan-out)

Each extraction keeps the platform contracts (events, services, outbox) unchanged; only the deployment topology changes.

### 26.3 Performance seams (no premature optimization)

Millions of records → partitioned ledgers + `tenant_id`-led composite indexes + cursor pagination (no `OFFSET` at scale). Heavy workloads → worker processes + `TaskQueue`. AI/Signal loads → provider adapters + event-driven consumers, independently scalable. Reporting → read models + replicas (§20). The rule: every scaling step above is additive; none requires re-architecting.

---

## 27. Testing strategy

| Level | Tooling | Gate |
|---|---|---|
| Unit | Vitest | services, policy logic, Money/rounding, effective-dating; **property tests** for money arithmetic, ledger balance, UoM conversion |
| Integration | Vitest + **Testcontainers Postgres** | real RLS, migrations, outbox, approvals — mandatory for anything touching SQL |
| API/contract | Supertest against OpenAPI | authz matrices positive+negative per endpoint (§13.3) |
| **Tenant-isolation suite** | dedicated Vitest project | cross-tenant attack tests on every tenant-owned table, **including AI context paths and connector/webhook payloads** (INV-03/14) |
| **Invariant suite** | dedicated Vitest project | automated assertions mapped to INV-01…INV-22 — one test per invariant where mechanically provable; the suite is the registry of proofs |
| **Localization contract tests** | pack test harness | each country pack passes the same harness: effective-dating, rule resolution, document snapshotting — plus an "adding country N+1 requires zero core changes" meta-test |
| **Industry-extension contract tests** | reference pack (test fixture, not a product) | proves Unknown Industry Test machinery: a fixture pack installs, registers entities/AI tools/automations/UI with zero core modification |
| E2E | Playwright | auth, RBAC, one golden flow per module, **Zero-Re-Entry golden chains** (quote→cash) |
| Accessibility | axe-core in Playwright | per-workspace baseline (§21) |
| Security CI | gitleaks, `pnpm audit`, dependency gating, ZAP baseline (later) | CI-blocking |

Rules: **security controls are proven by tests, not review.** The invariant suite is part of the definition of done for every PR touching boundaries.

---

## 28. CoreBase Signal boundary

**Strategically independent capability.**

- **UX**: Signal appears as a native CoreBase module (users see it in navigation like any module).
- **Architecture**: Signal integrates with CoreBase **exclusively through the platform contracts any external product would use** — platform events (outbox plane), published service APIs, webhook/event-subscription delivery, and its own scoped permissions. No private schema access to CRM internals; no undocumented side channels.
- **Validation**: the Phase 10 exit criterion requires Signal to run against a **separate deployment consuming the same contracts** — proving it can be sold to customers running external ERP/CRM systems.
- **Separability**: Signal remains technically separable from CoreBase ERP — it depends only on public platform contracts (events, service APIs, webhooks, its own scoped permissions), so it can be deployed and sold independently (§26.2).
- **AI**: Signal's intelligence features expose through the capability registry like any module (§14.4); Signal AI is not coupled to CoreBase CRM internals.

---

## 29. Composability in practice

A worked example of the composition and precedence rules (§25) at work — `Healthcare industry pack + Germany localization + Finance + Inventory + Payroll + a custom hospital workflow`:

- Entities: healthcare pack owns `patient`, `appointment`, `prescription` in its schema; Finance/Inventory untouched.
- Fiscal: the DE company's VAT and e-invoicing behavior come from `localization.de` ports; the healthcare pack's service pricing flows through Finance's normal tax resolution — no healthcare-specific tax code anywhere.
- Workflow: appointment→invoice chain uses standard Document + workflow contracts; the custom hospital workflow (tenant Studio definition) adds an approval step over registered events — it cannot change fiscal posting.
- AI: healthcare AI capabilities (e.g., appointment summarization) register via the pack manifest; they pass the same policy/audit path.
- Upgrade: each layer versioned independently; composition validation runs at upgrade (§25); the platform compatibility matrix governs what can co-install.

This example doubles as the acceptance scenario for the industry-extension contract tests (§27).

---

## 30. Phased implementation roadmap (refactored)

**Design change vs. v0.1:** AI *contracts* and automation *foundations* move early; *features* stay incremental. Frameworks precede their first consumers (localization framework → AZ pack; extension contracts → industry packs; marketplace contracts → marketplace).

| Phase | Scope | Exit criteria |
|---|---|---|
| **0 — Foundations & contracts** | Repo, monorepo tooling, CI, Docker dev env, boundary linter, **module manifest v2 schema**, **capability registry design (implemented as registry skeleton)**, **AI contracts: AIProviderPort, tool registration, risk classes, AI actor model, AI audit schema (no features)**, **automation contracts: workflow-definition schema, approvals primitive design, rule-model schema (no engines)**, **localization ports skeleton** (§11.3), **integration contracts: webhook + connector port schemas**, invariant test-suite scaffolding (INV-01…22 mapped), ADRs 0001–0016 approved | CI green; manifest+capability registry skeleton demonstrable; AI/automation/localization/integration contracts reviewed and approved; invariant suite runs (initially asserting scaffolding-level proofs); **no business features** |
| **1 — Core platform** | Tenancy, org/company/branch (company = fiscal boundary + country-pack binding), users, sessions, MFA-ready auth, RBAC + PolicyService, audit log + hash chain, module registry/lifecycle + **consent flow (INV-13)**, event bus + outbox, scheduler, jobs, **approvals primitive (API-level)**, files, settings/flags, API skeleton + OpenAPI, web shell (login, nav, user mgmt), tenant-isolation suite | cross-tenant suite passes; module install/enable/disable with consent works end-to-end with a reference module; approvals primitive demonstrable via API |
| **2 — CRM** | Contacts, companies (as Party extension), leads, deals, activities; CRM events published | deal lifecycle events consumed by webhook in test |
| **3 — Sales** | Quotes → orders → delivery handoff (contract) to inventory; pricing; approval hooks | order→inventory contract exercised; zero-re-entry documented for the chain so far |
| **4 — Purchase** | Vendors, RFQ, POs, approvals via the Phase 1 primitive | PO approval audited end-to-end (approvals primitive proven in a real flow) |
| **5 — Inventory + Integration platform v1** | Warehouses (branch-scoped), products/UoM, receipts/shipments, immutable stock ledger, threshold events; **webhooks + first connector port implementation + credential vault** | stock ledger provably consistent (property tests); external webhook consumer passes delivery/retry/signature tests |
| **6 — Finance/Invoicing + Localization framework validation** | Customer/vendor invoices, payments, credit notes, dunning, multi-currency; **AZ pack ships as first localization-framework consumer** (CoA template, VAT rules, fiscal calendar, e-documents from official docs only) | invoice/payment ledger balanced; **AZ pack passes the localization contract harness**; no AZ logic outside the pack (lint-checked) |
| **7 — Accounting foundation** | CoA (via localization port), journal entries posted deterministically from Phase 3–6 events, trial balance | trial balance always balances; postings idempotent from events; INV-18 tests pass |
| **8 — Automation engine** | Rules engine over Phase 0 contracts + Phase 1 primitives: triggers/conditions/actions, execution as audited least-privilege actor, loop protection, dry-run, versioned definitions | all four vision-example rules work via API/config; revoked-permission case tested (INV-06) |
| **9 — AI foundation** | AIProviderPort + first provider adapter, context broker, tool registry, AI audit; L1 copilot (read-only NL analytics over read models); document extraction as **L2 drafts** | AI cannot act beyond granted permissions (proven by tests); every AI action has an audit record; provider swap test passes |
| **10 — Signal** | Signal module consuming platform event/API contracts only | Signal runs against a separate deployment of the same contracts (§28 — CoreBase Signal boundary) |
| **11 — Industry Extension Framework validation** | Reference industry pack (fixture-grade, e.g., field-services) exercising entities, workflows, AI tools, UI registration | **Unknown Industry Test demonstrated end-to-end with zero core changes** |
| **12+ — Industry packs, Studio, more countries, marketplace (gated)** | Second country pack (proves framework: zero core changes); first real industry pack(s); Studio (per §10) when standard contracts have stabilized; marketplace only when §22.3 checklist is green | each ships as independently installable extension; composition validation (§25) demonstrated |

(HR, Payroll, Projects, POS, Manufacturing follow the standard-module pattern after Phase 12. Documents/POS hooks needed earlier — e.g., file storage in Phase 1 — arrive as platform primitives.)

---

## 31. Major risks & mitigations

| # | Risk | Sev | Mitigation |
|---|---|---|---|
| 1 | RLS misconfiguration → cross-tenant leak | **Critical** | forced RLS, non-owner role, registered-table lint, cross-tenant attack suite incl. AI/connector paths (§27) |
| 2 | Extension-layer chaos (industry × country × tenant overrides) | High | tier taxonomy (§8.1), declared conflicts, precedence rules (§25), composition validation at install/upgrade, composition report |
| 3 | God-core creep | High | core admission test (§6.4), graduation path (§9.4), core ADR review, boundary lint |
| 4 | AI overreach / prompt injection | High | actor model, risk classes, tool allow-lists, approval gates, injection controls (§15), AI denial metrics |
| 5 | Automation loop / cascade incidents | High | loop protection, execution budgets, rate limits, kill-switch per automation, dry-run + replay testing (§16) |
| 6 | Invented/incorrect government integrations | High (compliance) | INV-07: official-docs-only, SOURCES.md, review gate, feature-flagged rollout |
| 7 | Fiscal rule changes corrupt history | High | effective-dated rules, document rule snapshots, fiscal regression tests (INV-22) |
| 8 | Money/rounding/timezone bugs | High | NUMERIC + Money VO, property tests, UTC, tz-aware payroll tests |
| 9 | Marketplace introduces untrusted code paths | High | INV-20 standing rule; §22.3 gate; signed artifacts; declarative-first contributions |
| 10 | Studio weakens invariants | High | §10.2 controls; Studio isolation tests; approval-gated metadata changes |
| 11 | Outbox/Postgres throughput ceiling | Medium | partitioning, lag alerting, TaskQueue port → alternative queue; extraction seams |
| 12 | Module dependency tangle / upgrade breakage | Medium | manifest DAG validation, apiVersion ranges, upgrade test harness, public-api-only imports |
| 13 | Supply-chain compromise | Medium | §23.3; signed artifacts; minimal deps |
| 14 | Secret leakage | Critical | gitleaks, secret manager, rotation runbook, connector vaulting |
| 15 | Single-Postgres scaling wall | Medium | §26 additive scaling path; DB-per-tenant hatch |
| 16 | Key-person / docs drift | Medium | ADR discipline, invariants as tests, docs in repo |
| 17 | Cross-company document complexity underestimated | Medium | explicit company-context rule (§13.2); cross-company flows designed and tested in Phase 6–7, not improvised |
| 18 | UX complexity explosion as modules grow | Medium | capability-registry-driven shell, Simplicity Budget reviews per feature |

---

## 32. Architecture Decision Records requiring approval

ADRs live in `docs/adr/`. **0001–0006** existed as approved-pending proposals under v0.1 and are restated below (they were referenced by v0.1 but missing from the repo; reconstructed here for completeness). **0007–0016** are new decisions introduced by this v1.0.

All ADRs 0001–0016 are **Accepted** as of 2026-09-17 (see each ADR file for status).

| ADR | Decision | Status |
|---|---|---|
| 0001 | ADR process & format | Accepted (2026-09-17) |
| 0002 | Stack: TypeScript/NestJS/PostgreSQL/Drizzle/React+Vite/pg-boss | Accepted (retained per §4.1) |
| 0003 | Tenancy: shared DB + RLS, DB-per-tenant escape hatch | Accepted (retained & strengthened) |
| 0004 | Module system: npm-package modules, DB-tracked install state, no untrusted dynamic loading | Accepted (extended by 0009) |
| 0005 | Events: in-process bus + transactional outbox; pg-boss behind TaskQueue port | Accepted (retained) |
| 0006 | API: REST /api/v1, problem+json, cursor pagination, OpenAPI-from-Zod | Accepted (retained) |
| **0007** | **Extension tiers & precedence rules** (§8.1, §25): six-tier extension model; one module contract for all tiers; declared precedence for security/fiscal/domain/customization/presentation | **Accepted (2026-09-17)** |
| **0008** | **Company-level fiscal resolution** (§11.2): country packs bind per legal company; user locale stays user-level; multi-country tenants install pack unions | **Accepted (2026-09-17)** |
| **0009** | **Capability registry** (§8.5): machine-readable per-tenant catalog as the single discovery mechanism for AI, automation, integration, UI, Studio | **Accepted (2026-09-17)** |
| **0010** | **AI platform contracts in Phase 0** (§14–§15): AIProviderPort, tool registry w/ risk classes, AI actor model, AI audit schema — contracts only, features later (first real AI runtime at Phase 9) | **Accepted (2026-09-17)** |
| **0011** | **Risk-based AI autonomy classes** (§15.2) with CRITICAL = analyze/recommend only | **Accepted (2026-09-17)** |
| **0012** | **Approvals as a Phase 1 platform primitive** (§16.4) used by purchase, automation, and AI | **Accepted (2026-09-17)** |
| **0013** | **Localization framework before packs** (§11.4): ports + effective-dating + contract harness precede the AZ pack | **Accepted (2026-09-17)** |
| **0014** | **Industry Extension Framework & Unknown Industry Test** (§9, §30 Phases 0–1 and 11): fixture-pack contract tests from Phase 0–1; full end-to-end validation at Phase 11 | **Accepted (2026-09-17)** |
| **0015** | **Invariant test suite as release gate** (§3, §27): INV-01…22 with test-backed proofs, part of definition of done | **Accepted (2026-09-17)** |
| **0016** | **Marketplace posture** (§22): contracts-first; signed artifacts; no untrusted runtime code (INV-20) stands until proven otherwise | **Accepted (2026-09-17)** |
| **0017** | **Python-first server-side platform**: supersedes ADR-0002 for server-side/platform development only — Python 3.12+ / Pydantic v2 / FastAPI / SQLAlchemy 2.x + Alembic; frontend remains TypeScript (React 18 + Vite) | **Accepted (2026-09-18)** |

---

## 33. Phase 0 scope & explicit non-goals

### 33.1 Phase 0 delivers (contracts, boundaries, foundations — no features)

1. Repository/monorepo scaffolding, CI pipeline, Docker dev environment, boundary linter.
2. **Module manifest v2** (§8.3) with pack tiers, capability declarations, AI/automation contributions.
3. **Capability registry skeleton** (§8.5) — registry mechanics only, no consumers beyond tests.
4. **AI contracts** (§14.2, §15): `AIProviderPort` interface, tool-registration schema with risk classes, AI actor model, AI audit record schema. No provider integration, no AI features.
5. **Automation contracts** (§16): workflow-definition schema, rule-model schema, approvals primitive design. No engines.
6. **Localization port skeletons** (§11.3) + effective-dating convention (§19.4) + pack test-harness design.
7. **Integration contracts** (§18.2): webhook and connector port schemas.
8. **Invariant test suite scaffolding** (§3, §27) with initial proofs (boundary lint = INV-01/02/04/11; CI scans; scaffolding-level checks for the rest).
9. ADRs 0001–0016 reviewed and approved.

### 33.2 Phase 0 explicit non-goals

No business modules. No ERP features. No Studio. No AI provider integration or AI features. No workflow/rules engines. No country pack content (not even AZ). No marketplace. No Kubernetes. No Redis. No microservices. No data platform. **Nothing in Phase 0 may make an architectural decision that a later ADR would need to reverse** — that is precisely what the contracts-first scope prevents.

### 33.3 Standing architectural questions (tracked, unresolved)

| Question | Owner/when |
|---|---|
| Hosting target & cloud provider (affects secret manager, managed Postgres, regions) | ADR before Phase 1 deploy |
| Regional data-residency model (tenant→region assignment) | ADR when first non-local-region tenant requires it |
| Inbound enterprise SSO federation (SAML/OIDC) contract shape | Phase 1 contract, implementation later |
| Studio metadata compiler design details | ADR before Studio phase (§10) |
| Licensing/commerce model for marketplace | gated on §22.3 |
| Physical-isolation tier (dedicated DB) commercial packaging | demand-driven, seam preserved (§12.3) |

---

*End of Architecture v1.0 (approved 2026-09-17). Changes to §2, §3, §8, §11, §14–§16, §22, §25 require an ADR. The next step is Phase 0 per §33 — nothing more.*

