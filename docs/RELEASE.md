# Modular release preparation

CRM and Helpdesk remain the original commercial candidate. Projects & Tasks now
has an independent backend, live UI and workflow acceptance; its installation and
scope are described in [the module guide](../packages/python/corebase_projects/README.md).
Other existing modules need their own workflow acceptance before sale.
HR/Automation remain previews.
This guide is a deployment recipe, not evidence of a public production rollout.

## Commercial deployment model

The first paid release uses **one separate installation per customer**. Give each
customer a dedicated database, storage directory, runtime/migrator credentials,
vault key, service configuration and backup destination. Never reuse customer
data directories or secrets between installations.

The operator sets `COREBASE_MODULES` to the modules purchased by that customer.
Only those business routers are composed. Tenant activation/consent and user
roles remain additional checks. The interface cannot make an unselected module's
business routes available. Selling an additional module is an operator-controlled
configuration change followed by migration, restart and workflow verification.
Disabling a module retains its historical data.

This model does not require a shared multi-tenant billing service or an online
license server. Purchase records and subscription administration remain an
operator responsibility. Configuration controls product availability; it is not
tamper-resistant licensing against someone who controls the server or source.
Future modules follow the same composition boundary and shared-foundation rules.

## Linux VPS

Use Python 3.12, PostgreSQL 16 and nginx on a supported Linux distribution.
Build the frontend during packaging; Node is not required on the running server.
Create a dedicated `corebase` OS account, `/opt/corebase/venv`, the checkout at
`/opt/corebase/current`, and writable `/var/lib/corebase/storage`. Install
`requirements-runtime.lock` and the application wheel in that venv. The runtime
lock excludes test binaries, linters and audit/development tooling. The full
`requirements.lock` remains the development/CI environment.

Provision database roles with the separation shown in
`docker/postgres/init/01-roles.sql`, replacing every public development password.
The runtime role must remain NOSUPERUSER/NOBYPASSRLS. The migrator owns the
database/schema and retains BYPASSRLS for maintenance. PostgreSQL stays on
loopback; expose only SSH and HTTPS/HTTP through your VPS firewall.

Copy `deploy/linux/app.env.example` to `/etc/corebase/app.env`, substitute the
domain, encoded DB password, SMTP details and a new random vault key. Store it
with mode 0600. Put `COREBASE_DATABASE_MIGRATOR_URL` separately in root-owned
`/etc/corebase/operator.env` (see the operator example); do not give the running
application this file. Point `COREBASE_PG_BIN` at the PostgreSQL 16 client tools.
Keep the vault key in a separate encrypted recovery location. Losing it makes
restored encrypted integration credentials unreadable.

Run migrations with the operator environment loaded:

```sh
/opt/corebase/venv/bin/python -c 'from corebase_core.migrations.runner import run_migrations; run_migrations()'
```

Provision the first tenant through the existing audited `provision_tenant`
maintenance API. There is no public tenant signup. Register/install/consent/enable
only the modules included in the contract, then assign user roles explicitly.
Deployment selection and tenant activation are not billing or license enforcement.

Install `deploy/linux/corebase.service`. Provision a trusted TLS certificate for
the real domain, substitute `YOUR_DOMAIN` in `deploy/linux/nginx.conf`, then run
`nginx -t` before enabling the site. The template redirects HTTP to HTTPS, forwards
to loopback, adds browser security headers, and limits authentication requests.
See [nginx rate-limit documentation](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html).
These systemd/nginx templates have not been executed on this Windows workstation.

Monitor `/api/v1/health` for process liveness and `/api/v1/ready` for database
connectivity. Alert on non-200 readiness and repeated service restarts, and ship
the systemd journal to your chosen monitor. Readiness does not prove migrations,
SMTP delivery or business workflows. Exercise those before accepting traffic.

## Email and account recovery

Use authenticated SMTP with STARTTLS on port 587. The integration uses Python's
standard library, with no provider SDK. Configure the sender's DNS/authentication
as required by your provider, then test an email to an address you control.
`COREBASE_PUBLIC_URL` must be the real HTTPS origin; reset URLs never trust Host.
Public recovery responses are generic. Links expire, are single-use, and only
their hashes are stored. Per-account cooldowns and nginx request limits reduce
email abuse. Reset/change revokes all existing sessions.

No sender/domain/SMTP credentials have been supplied, so real delivery is not
verified. Team creation offers either an email invitation (recipient chooses
their password through the one-use link) or a password account without email.
Administrators can resend invitations; cooldowns apply. Neither path assigns
roles automatically. The password-account option does not force an initial
password change; choose email invitations when that onboarding flow is needed.

## Backup and restore drill

Stop the API and every worker before backing up: the database and storage must
represent the same quiet period. From the operator environment:

```sh
python -m corebase_application.backup create --output /var/backups/corebase/NEW_BACKUP --application-stopped
python -m corebase_application.backup verify /var/backups/corebase/NEW_BACKUP
```

The backup covers the entire database, including new module tables, plus local
stored objects and SHA-256 file inventory. It contains sensitive unencrypted
business data; restrict access and copy it to encrypted off-server storage.
Passwords in config and the vault key are not included. Keep configuration,
role provisioning and the vault key separately recoverable. A checksum detects
accidental alteration; it does not authenticate an untrusted archive.

Create a fresh database owned by the migrator on a PostgreSQL server with the
same runtime/migrator roles. Set `COREBASE_RESTORE_DATABASE_URL` to that database:

```sh
python -m corebase_application.backup restore /var/backups/corebase/NEW_BACKUP --storage-target /var/lib/corebase/RESTORED_STORAGE
```

Restore refuses a nonempty database or existing storage destination. It runs
database restoration in a single transaction and preserves runtime grants and
RLS. Only restore trusted backups. PostgreSQL documents these semantics in
[pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html).
Point an isolated app instance at the restored DB/storage with the original
vault key, then verify login, module access, records, attachments and an encrypted
integration credential before switching traffic. Never switch traffic merely
because the restore command exited successfully.

The supplied backup timer runs daily at 03:00 UTC, stops/restarts the API using
a shell trap, and needs both environment files. Add future workers to the same
stop/start procedure. Define retention and off-server replication for your
business requirements; the script deliberately does not delete old backups.
Practice restoration regularly and record actual recovery time/data loss.

## Adding modules later

Keep modules behind their existing public router/service boundary and let the
outer `corebase_application` composition select them. A new module must supply:

1. A namespaced manifest and explicit permissions, migrations, a public router,
   and tests with that module alone plus the shared foundation.
2. Tenant activation/consent enforcement on every execution path, including any
   future worker. Installing a module must not grant user roles.
3. A frontend descriptor, shared shell/forms, helpful empty states, and its own
   complete workflow acceptance. Hide unsupported actions in live mode.
4. Module-owned reports/imports; consume sibling data only through an optional
   integration contract. CRM and Helpdesk reports now follow this ownership.
5. Upgrade and restore acceptance. The whole-database backup automatically
   includes new tables; migrations stay forward-only and old module data remains
   intact when a module is disabled.

Do not add a new service, database or container merely to add a module. Revisit
that only when measured deployment or isolation needs justify it.

## Still needed before sale

Real domain/SMTP setup, VPS execution of the deployment recipe, operator-led
tenant/module provisioning, off-server backup monitoring, operator purchase
records, and release acceptance by actual users. Billing integration remains
separate from module activation; SMTP delivery needs its own acceptance test.
