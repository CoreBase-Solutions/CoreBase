# Running CoreBase

CoreBase needs Python 3.12+ and PostgreSQL 16. Docker is optional. Node is only
needed for the retained JavaScript tooling, not for the application server.
That tooling supports Node 22.13+ on the 22.x line, or Node 24+.

The [browser client](../apps/web/README.md) implements the supplied `Design/`
references. `corepack pnpm build:web` builds assets that the Python server serves
at `/app/`. Live access still requires tenant activation, consent and user roles.

## Persistent local workspace without Docker

With the Python environment installed, run from the repository root:

```powershell
corepack pnpm build:web
.venv/Scripts/python.exe -m corebase_application.dev run
```

Open **http://127.0.0.1:8000/app/**. Sign-in details are written to
`.data/local/login.json`. This development-only launcher uses the bundled
PostgreSQL binaries, applies migrations, and provisions a local administrator
with CRM, Helpdesk and Projects activated, and sample CRM/Helpdesk records.

For an existing local workspace, run `dev enable-projects` once before restarting
`dev run`. This explicit development command grants and audits Projects access
for the dedicated local administrator and activates Projects. It leaves other
modules alone and refuses to re-enable deliberately disabled Projects access.
See [Projects & Tasks](../packages/python/corebase_projects/README.md) for the
independent module and production setup requirements.

The database listens on loopback port 55432, uses generated passwords and SCRAM
authentication, and retains normal PostgreSQL durability settings. Database,
credentials and stored files stay in the ignored `.data/local` directory.
Keep that directory private and back it up if its data matters. The launcher
does not overwrite your root `.env`; it sets configuration for its own process.

Ctrl+C stops the application. To stop PostgreSQL while preserving its data:

```powershell
.venv/Scripts/python.exe -m corebase_application.dev stop-db
```

Run `dev run` again to resume. `dev init` initializes without starting the web
server. For an opt-in HTTP integration check while the app is running, use
`corepack pnpm check:live`. It writes identifiable test records to this dedicated
local workspace, checks authorization and ticket retry behavior, and saves
results to `.data/local/verification.json`. It does not perform browser UI QA.

## Python environment (PowerShell)

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.lock
.venv/Scripts/python.exe -m pip install -e . --no-deps
Copy-Item .env.example .env
```

If Python 3.12 is not installed, install it first. Do not assume an arbitrary
newer interpreter can use every pinned binary dependency in the lockfile.

## Choose a PostgreSQL setup

For a native PostgreSQL installation, create the development database as its
administrator, then run the same role setup used by Compose:

```powershell
createdb -U postgres corebase
psql -U postgres -d corebase -v ON_ERROR_STOP=1 -f docker/postgres/init/01-roles.sql
```

Alternatively, with Docker already installed:

```powershell
docker compose up -d postgres
```

Compose exposes PostgreSQL only on localhost. The SQL recipe contains public
development passwords. Production operators must provision separate credentials
and keep the runtime role without superuser, DDL or RLS-bypass powers.

Initialization scripts run only for a new database volume. Existing development
volumes require an administrator to apply the corrected role SQL explicitly.
Do not delete a volume containing data to apply this change.

## Migrate and run

```powershell
.venv/Scripts/python.exe -c "from corebase_core.migrations.runner import run_migrations; run_migrations()"
.venv/Scripts/python.exe -m corebase_application.runtime
```

Open `http://127.0.0.1:8000/login`. The runtime also installs as `corebase` in
the virtual environment, with `--host` and `--port` options. Use this launcher on
Windows: it selects the event loop required by psycopg. Tenant creation remains
an operator task through `provision_tenant` using an explicit maintenance session;
there is no public self-service signup or default customer account.

Set production environment, deployment-specific secrets, HTTPS/proxy configuration,
backups and operational controls before exposing the service publicly. The native
launcher defaults to localhost; it is not a complete production hosting recipe.

## Select modules

In `.env`, choose any combination:

```dotenv
COREBASE_MODULES=["sales","inventory"]
```

Supported names: `crm`, `sales`, `purchase`, `inventory`, `helpdesk`, `accounting`.
Use `[]` for foundation only. Unknown and repeated selections fail at startup.
Restart the process after changing deployment selection.

Each tenant must separately register the module's shipped manifest, mark it
available, install it, consent to declared permissions and enable it through
the `/api/v1/modules` APIs. Development API documentation is at `/api/docs`.
Role permission assignment remains separate. Existing tenants whose business
routes previously worked without activation must complete this lifecycle before
using the production composition after upgrading.

The shared platform and Business Foundation are always present. The modules page
shows registered selected modules and their status. It does not yet provide
purchase, activation controls or complete business workspaces. Commercial
entitlement and subscription billing are not implemented.

## Validate without Docker

```powershell
.venv/Scripts/python.exe -c "import postgresql_binaries; print(postgresql_binaries.bin())"
.venv/Scripts/python.exe -m pytest packages/python tooling/python
.venv/Scripts/python.exe -m ruff format --check packages/python tooling/python
.venv/Scripts/python.exe -m ruff check packages/python tooling/python
.venv/Scripts/python.exe -m mypy
```

The PostgreSQL test harness creates disposable native database processes. It
does not use your configured application database. Database tests openly skip
when the native binaries are unavailable; a skipped gate is not a verified gate.
