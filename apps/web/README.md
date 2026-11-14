# CoreBase browser client

React + TypeScript, styled from the six reference PNGs in `Design/`. Shared
components provide the dark workspace, module launcher, tabs, metric cards,
charts, record tables, dialogs and forms. CSS and SVG handle the visuals;
there are no component, charting, icon or routing libraries.

## Run locally

From the repository root, using the pinned pnpm version:

```powershell
corepack pnpm install --frozen-lockfile
corepack pnpm dev:web
```

Open **http://127.0.0.1:5173/app/?preview=1** for the six reference screens.
Preview data is fictional; changes stay in memory and reset on reload. Preview
mode never calls business write APIs. All module icons, tabs, record search,
sorting, pagination, detail dialogs, preview forms and CSV exports are usable.

For a persistent local workspace with CRM and Helpdesk provisioned, run:

```powershell
corepack pnpm build:web
.venv/Scripts/python.exe -m corebase_application.dev run
```

Open **http://127.0.0.1:8000/app/** and use `.data/local/login.json` for sign-in
details. No Docker or separate database installation is required. See the
[development guide](../../docs/DEVELOPMENT.md) for stopping and resuming it.

For an already configured database, start the Python server separately:

```powershell
.venv/Scripts/python.exe -m corebase_application.runtime
```

Open **http://127.0.0.1:5173/app/** and sign in with an existing provisioned tenant
account. The Vite dev proxy forwards `/api` requests to the Python server on
port 8000. Credentials are not stored in localStorage; the existing HttpOnly
session cookie is used on the same origin.

## Production assets

```powershell
corepack pnpm build:web
.venv/Scripts/python.exe -m corebase_application.runtime
```

Open **http://127.0.0.1:8000/app/**. FastAPI serves `apps/web/dist` directly;
Node and Vite are not needed at runtime. Deploy the built folder with the Python
application, or set `COREBASE_WEB_CLIENT_DIR` to its absolute deployment path.
Do not expose Vite's development server as the production application.

The Python wheel does not contain the frontend build. Build/copy these static
assets as a separate deployment step. API-only deployments remain supported
when no build is present.

## Connected behavior

- Server-resolved module activation, consent and role grants determine live
  launcher visibility and write affordances. Backend authorization remains
  authoritative on every operation.
- CRM: contact, company/party and deal lists; contact and deal creation using an
  existing shared Party. Contact/deal details show record-scoped activity history
  and allow notes, calls and meetings. Open deals support stage changes and
  explicit won/lost outcomes. Activity is not fetched as an unscoped task list.
- Helpdesk: ticket and customer/party lists; unassigned-ticket filtering; ticket
  creation using existing company and customer records. Ticket creation uses
  a stable idempotency key for retries within the open form.
- Ticket details include metadata editing, assignment to the current user,
  public replies, permission-gated internal notes, legal status transitions,
  resolution summaries and reopening with a reason. Replies are recorded in
  CoreBase; outbound delivery remains unimplemented.
- Live overviews show active work grouped by deal stage or ticket status and
  open those records directly. Counts describe only the loaded records. Empty
  lists offer a creation action only to users with the matching permission.
  Unfinished task, knowledge-base and SLA tabs are hidden in live mode.
- Companies and Customers support creating shared people/organizations without
  leaving the workspace. Contact, deal and ticket forms can explicitly create
  and select a new customer with the Foundation manage permission. This saves
  the customer immediately; cancelling the surrounding form retains it.
- Customer details store contact information and show server-filtered contacts,
  deals and tickets with incremental loading. Each related section requires its
  module to be active and the exact read permission. Contact creation can link
  a person to their customer organization. Contact details record reachability;
  they do not send messages or verify email addresses.
- Sales, Purchase, Inventory and Accounting use the shared shell and their
  existing record-list APIs when those modules are available.
- Reports export the current module's loaded records as CSV. Exported text is
  escaped and spreadsheet formula prefixes are neutralized.
- Profile menu → Team & access opens `/app/settings`. Account creation,
  enable/disable, role creation, permission previews, assignment and revocation
  use the platform APIs with separate read/manage permission checks. Accounts
  start with no roles. SMTP invitations let recipients set their first password
  using an expiring one-use link; administrators can resend invitations. The
  password-account option still requires sharing its initial password separately.
  Self-disable and
  self-revocation are blocked server-side. Disabling revokes existing sessions;
  re-enabling requires a fresh sign-in. Role grants are additive and remain
  subject to module activation/consent. Role templates select permissions without
  granting them automatically. Custom roles can contain only the administrator's
  currently effective explicit permissions; wildcard grants are not authored here.

Live CRM contacts/deals, Companies and Helpdesk tickets/Customers use server-side
search and filters with 25-record pages. A one-record lookahead determines whether
Next is available; no guessed total page count is displayed. Search is a literal,
case-insensitive substring (ticket search also includes description and number).
Status, priority, ownership, activity and customer-type filters are available
where applicable, with stable newest/oldest ordering. Stage filtering is exact.
CSV export from these lists includes the current page. CRM and Helpdesk have
module-owned summary APIs over all tenant-visible records, gated by exact read
permissions. CRM pipeline values are exact decimal strings grouped by currency.
Their Reports tabs export complete aggregates. Recent-record lists and the
generic dashboard still sample up to 50 records; other modules retain local
search/pagination. SLA metrics and health claims are not invented.

Home → Workspace setup links to company creation, customers and team
administration. Companies/Customers have a CSV import preview: 200 rows maximum,
256 KB maximum, strict known columns, validation before commit and durable retry
protection. Imports create shared customers/contact details, not CRM contacts.
They do not merge existing customers. Password/security and email recovery use
the shared platform, independent of business modules. See [release setup](../../docs/RELEASE.md)
for SMTP configuration, backups and Linux deployment.

HR and Message Automation have design-preview screens but no live backend
modules. Knowledge Base, HR workflows, campaign dispatch, notification delivery,
server-wide reporting, and company-scoped SLA management are not implemented by
this frontend. Unsupported live actions are disabled or clearly described as
not connected. The existing administration UI remains at `/users-ui` as well.

## Validation

```powershell
corepack pnpm build:web
corepack pnpm test:web
corepack pnpm lint
```

With the dedicated local workspace running, `corepack pnpm check:live` exercises
the actual frontend API helper against the server. It creates persistent test
records, checks cookie sessions, exact decimal values, ticket idempotency,
permission denials and module independence. Results are saved under
`.data/local/verification.json`; this is an HTTP integration check, not browser
automation.

Tests cover API errors, cookie-based requests, idempotency headers, CSV safety,
permission-based affordances, rendering of all six references and HTML escaping.
Render tests do not substitute for browser screenshot, keyboard or responsive
layout QA. No browser was connected during the initial implementation, so that
visual verification remains outstanding.
