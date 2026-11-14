# Product and structural remediation — updated 2026-10-26

The product owner's priorities are independent business modules that compose
together, simple user workflows, and a lightweight runtime. This document records
implemented work and remaining product gaps; it is not a production certification.

## Implemented

- Independent Projects & Tasks module: project ownership/status, task boards,
  My tasks, assignees, due dates, priorities, comments and optional CRM/Helpdesk
  record links. Version conflicts, completion guards, tenant isolation and
  exact role permissions are enforced in the backend. No new runtime dependency.
- Shared company/customer/team onboarding, CSV customer import preview with
  atomic commits and durable retry protection, and account security screens.
- SMTP invitations/recovery through a replaceable delivery contract; one-use,
  expiring hashed reset tokens and session revocation after password changes.
- CRM and Helpdesk reports aggregate all permitted records rather than the
  first loaded page. Currency totals remain exact and separate by currency.
- Whole-install database/storage backup, integrity checking and a real restore
  drill proving persisted records, runtime grants and forced RLS survive.
- A 32-package runtime lock separate from the 69-package developer environment;
  the production wheel excludes tests/tooling and passes fresh-venv smoke checks.
- Linux systemd/nginx/backup timer templates and database-readiness endpoint.
  Production execution still needs server/domain/email configuration.
- Real in-app browser acceptance for contact activities, ticket lifecycle,
  customer CSV import, role previews, phone layout and keyboard focus return.

- Explicit first-party module composition with isolated or combined selections.
- Tenant activation and permission-consent gates on composed business routes;
  role checks remain mandatory, including for wildcard administrators.
- Request-local policy resolution avoids a separate module-state database
  transaction for every router gate.
- Optimistic lifecycle transitions reject stale concurrent updates.
- Re-enabling a module cannot skip consent after its permissions were revoked;
  genuinely permission-free modules do not require fictitious permission consent.
- Domain package imports no longer eagerly load HTTP adapters.
- Accounting and Helpdesk services grouped by responsibility with stable facades.
- Correct package identification for nested files in the boundary scanner;
  explicit deployment-layer rules without weakening business-module boundaries.
- Smaller configurable database pools and validation of invalid operational
  settings before startup.
- Native Windows launcher uses a database-compatible selector event loop.
- Corrected development role bootstrap, localhost-only Compose port, and native
  PostgreSQL setup instructions. Docker remains optional.
- Template assets explicitly included in built distributions.
- User web lists bounded and paginated, form bounds aligned with the API,
  accessible focus/skip controls and responsive table containers.
- Opening another page reuses a session-validated CSRF token rather than
  invalidating existing forms; logout clears both session and CSRF cookies.
- Journal drafting loads referenced accounts in one tenant-scoped query instead
  of one database round trip per journal line.
- Working module-status page replaces a dead navigation link; unfinished links
  and internal phase explanations removed from the home page.
- Unexpected Helpdesk errors return a generic server error rather than exposing
  exception details as a client error. Permission failures retain 403 semantics.
- Migration runner removes its temporary configuration even when migration fails.
- The locked `certifi` trust bundle is updated to 2026.10.19 for
  [PYSEC-2026-4320](https://osv.dev/vulnerability/PYSEC-2026-4320).
- Updated ESLint and TypeScript lint dependencies to remove vulnerable
  transitive packages. Removed unused Turbo dependency and configuration rather
  than carrying a task runner that no application script calls.
- CI prepares PostgreSQL before the full suite, avoiding silent binary-related
  skips and redundant reruns; a dedicated Windows job covers native startup.

## Required before commercial release

1. Operator-controlled commercial entitlements, subscription lifecycle and
   purchase/billing integration. Tenant activation is not payment enforcement.
2. Complete business workspaces, onboarding and task-focused CRUD flows for all
   sold modules; validate them with actual users and accessibility tooling.
3. Optional integration consumers with end-to-end document-flow tests. Current
   events and handoff contracts are not proof of a complete business chain.
4. Equivalent lifecycle enforcement for future non-HTTP workers and integration
   actors. The new composed HTTP gates do not automatically protect a separately
   constructed service or a custom `create_app(extra_routers=...)` deployment.
5. Production deployment, backups and restore drills, monitoring, load budgets,
   independent security review and supported upgrade procedures.
6. Reconcile older phase plans and historical audit reports against current code.
   Their old inventories and test counts are not current verification evidence.

Independent module selection currently uses one shared install and one ordered
migration chain. It does not yet mean separately published wheels, isolated
databases per module, or automatic removal of historical module data.

## Verification results

- Baseline: 849 tests passed before changes.
- Current Python source suite: 913 tests passed, including real PostgreSQL gates.
- Browser client: production build and 24 API, CSV, permission and render tests pass.
- Dedicated local HTTP checks: 15 passed; browser evidence is recorded under
  `.data/release-qa` in this workspace.
- Ruff formatting/lint, strict Mypy, architecture scanner and JavaScript lint pass.
- Python locked-dependency audit and pnpm audit report no known vulnerabilities
  after the dependency fixes.
- Native role initialization and actual HTTP authentication pass without Docker.
- The built wheel includes templates, migrations and the launcher; its installed
  copy renders the login page successfully.

The suite still emits upstream test/client deprecation warnings. The Docker
engine itself was not available for a container startup test; the exact SQL
bootstrap was instead executed and verified against fresh native PostgreSQL.
No production deployment, real SMTP delivery or independent penetration test
was performed. Selected CRM/Helpdesk workflows now have real browser validation;
this does not certify every browser, assistive technology or workflow.

## Design-based frontend

The six reference screens in `Design/` now have a React/TypeScript implementation
in [apps/web](../apps/web/README.md). Shared controls and CSS/SVG visuals follow
the supplied patterns. Preview mode is explicitly labeled and uses only sample
data. Live CRM and Helpdesk records and supported create actions use the existing
APIs; module visibility and write affordances follow server-resolved scope.

The built client is served at `/app/` by the native Python application. API-only
deployments remain valid without a build. HR and Message Automation remain
preview-only. Desktop and phone-width browser QA now covers the primary CRM and
Helpdesk flows; broader device/accessibility and user acceptance remain required.
See [release preparation](RELEASE.md) for deployment, restore and extension rules.
