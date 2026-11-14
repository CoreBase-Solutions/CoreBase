# ADR-0027: Independently deployable business modules and simple native runtime

Status: Accepted — 2026-10-23, implementing the product owner's instruction.

## Decision

CoreBase is sold by business module. Every business module must work with the
shared platform and Business Foundation without requiring another purchased
business module. The shared foundation is included infrastructure, not an
additional business module that a customer must buy to use Sales or Helpdesk.

`corebase_application` owns deployment composition. It may import platform,
foundation and first-party business modules. Those layers may never import the
composition package. Configuration selects a static allowlist; arbitrary Python
plugin loading is prohibited. `COREBASE_MODULES=[]` runs only the foundation.

The production composition applies separate checks:

1. The module is included in this deployment.
2. The tenant has enabled the module through the audited lifecycle.
3. The tenant has consented to the requested permission.
4. The user has an explicit role grant authorizing the requested operation.

Tenant activation and consent are read per request. A wildcard administrator
cannot bypass an inactive module or revoked consent. Disabling Sales does not
disable Inventory. Platform administration remains accessible so administrators
can resolve activation and consent problems.

Commercial purchase/subscription entitlement is a separate, still-unimplemented
operator-controlled concern. Tenant-admin activation is NOT proof of purchase.
No UI or API should describe these lifecycle gates as payment enforcement.

## Connections between modules

Shared party identity, company context, numbering, units, money and permission
contracts belong in the foundation/platform. Business modules communicate using
published contracts and events; they do not import sibling implementations.
An optional integration must be enabled only when both participating modules
are available and active. Absence of that integration must leave standalone
workflows usable. Existing handoff events do not by themselves demonstrate a
complete automated order-to-cash or procure-to-pay implementation.

## Structure

Keep module files grouped by responsibility: accounts, journals, posting,
reversals; tickets, teams and SLA. Existing `services` imports remain supported
through small facades. HTTP adapters load on demand; importing domain services
must not initialize FastAPI. Public contracts remain stable during this cleanup.
`corebase_platform` is the legacy contract facade; `corebase_core` supplies
runtime primitives. Neither replaces the deployment composition root.

One ordered migration history is retained to keep upgrades deterministic. Its
current location under `corebase_core/migrations` is historical: module-specific
revisions still own business tables, not platform behavior. All schema tables
are currently migrated even in a deployment selecting only one module. Selection
is not yet separate wheel distribution or per-module schema provisioning.

## Simplicity and deployment

The interface must use business language, show only permitted actions, avoid
dead links, support keyboards and narrow screens, and bound list queries.
Business workflows still need complete user interfaces and usability validation.

Docker is optional. The lightweight runtime is Python plus PostgreSQL. Keep the
Compose database recipe as a convenience for developers who already use Docker;
do not require Docker Desktop, Node, Redis or Kubernetes to run the Python app.
PostgreSQL remains necessary because row-level security, transactional ledgers
and database invariants depend on it. SQLite is not an equivalent replacement.

## Verification

- Fresh-process tests for each module prove no sibling imports or routes.
- Domain imports are tested without loading FastAPI.
- Real PostgreSQL tests exercise standalone activation, role denial, revoked
  consent, cross-tenant activation isolation and independent disabling.
- The exact development bootstrap SQL runs twice on a fresh PostgreSQL cluster,
  verifies restricted runtime privileges and applies the real migration chain.
- A real native HTTP server authenticates against PostgreSQL on the host OS.
