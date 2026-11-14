# Shaeeg + Codex missions

Owner: `@Shaeeg`, Git author `Shaeeg <shaeegm@gmail.com>`. Codex implements this track. See [PLAN.md](PLAN.md) for ordering and [CONTRIBUTING](../../CONTRIBUTING.md) for branch/review rules.

## Purchase save recovery and request reuse

New standalone purchase orders and RFQs retain the same save key through a lost response. The server serializes each key by tenant, actor and document kind. The browser can reopen the saved record or complete the original request. A purchase order edited after creation directs the user to the order list. RFQ search filters literal reference and item text and status before pagination. The RFQ copy form keeps ordered quantities and optional target prices and opens a separate draft after review. [Odoo Purchase model](https://github.com/odoo/odoo/blob/19.0/addons/purchase/models/purchase_order.py#L97-L110)

All 46 targeted Purchase PostgreSQL tests and 37 frontend tests passed. Standalone browser checks covered lost responses, RFQ copying and filtering, archived suppliers, reader access, purchase order copies and receipts. The combined Purchase, Inventory and Sales flow and print views passed. The updated preview uses existing local data at port 8005. This batch needs no migration.

## Accounting journal entry search

Journal entries support literal reference or memo search, inclusive dates and status within the selected company. Filters apply before pagination and stay in place when returning from an entry. This adapts Odoo's date and entry-type filters to the CoreBase journal list. [Odoo reporting filters](https://www.odoo.com/documentation/19.0/applications/finance/accounting/reporting.html#report-filters-and-options)

All 12 Accounting PostgreSQL tests and 37 frontend tests passed. Chromium verified journal search and the balance drilldown on phones, including entry-reader access. The updated preview runs on port 8004 with existing data. This change needs no migration.

## Inventory stock search

The Stock view searches a selected warehouse by literal product name or code before pagination. Catalog readers receive product labels and units with the balance page. Warehouse-only readers retain the original balance response. This adapts Odoo's location-based stock workflow to CoreBase warehouses. [Odoo Locations report](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/inventory/warehouses_storage/reporting/locations.html)

All 44 Inventory PostgreSQL tests and 37 frontend tests passed. Chromium verified keyboard search, exact stock quantities, stock history, and warehouse-only access. The updated preview uses existing local data at port 8003. This change needs no migration.

## Purchase order duplication

CoreBase adapts the Odoo Purchase copy workflow by opening an editable order form with the available supplier and company, original currency, and exact ordered lines. Saving creates a separate draft through the existing Purchase API. [Odoo Purchase copy behavior](https://github.com/odoo/odoo/blob/19.0/addons/purchase/models/purchase_order.py#L69-L110)

All 37 frontend tests, the build, typing, lint and team checks passed. Standalone Purchase browser checks verified a copy from a received order linked to a supplier request, cancelling, replacing an archived supplier, read-only access and the existing receipt workflow. The verified build is live on port 8002.

## Quotation duplication

The first Odoo workflow comparison used the Sales copy behavior and the Enterprise extensions at `8d254a5843b`. CoreBase's **Duplicate quotation** prefills the existing new quotation form from an open or converted quotation. Saving creates a separate quotation through the existing API. The form requires an active customer and keeps copied amounts and line order. [Odoo Sales copy behavior](https://github.com/odoo/odoo/blob/19.0/addons/sale/models/sale_order.py#L948-L962)

Chromium verified review and cancel without writes, a saved copy, archived customer replacement, converted sources, read-only access, and the existing lost-response recovery. The verified build is live locally at port 8002.

## Quotation save recovery

The Sales form keeps the same request key after an uncertain create response and offers **Retry save**. The service scopes the key to the tenant and actor, serializes retries and reopens the unchanged saved quotation. A retry after an intervening edit or conversion directs the user to the quotation list. This change needs no migration. The updated local preview uses port 8002 with the existing data.

All 80 targeted Python tests and 37 frontend tests passed, along with the build, typing, lint and team checks. Chromium covered an unsent request, a lost response after commit, an intervening edit and navigation across the live modules.

## Sales price editing and document currency

The price editor saves against the active row it opened. Creating a price requires an unused product code for that customer. The server checks both conditions under the existing price lock, and the browser offers to reload after a conflict. Existing API callers can omit the new field to keep the original upsert behavior.

Sales and Purchase validate currency codes before storage. The browser uppercases ASCII letters and lets validation reject other characters. Purchase returns a controlled conflict for invalid codes on requests and orders.

The updated preview uses the existing local data at port 8001. This checkpoint requires no migration.

The full suite passed 1,024 Python tests on real PostgreSQL with 25 existing deprecation warnings. All 37 frontend tests, strict typing, lint and the build passed. Chromium verified two-tab pricing conflicts, archive recovery, the combined stock workflow and Sales and Purchase printing.

## Shared workspace styling

The local `codex/unified-workspace-style` branch uses one header, tab style and content width across the business modules. Common styles define fields, buttons, tables and panels. The launcher keeps the dark mauve theme and gives Sales, Purchase, Inventory, Accounting and Projects distinct icons. Tabs wrap on phones, and wide tables scroll inside their panels.

The production build, lint, team checks and all 37 frontend tests passed. Chromium verified live workspace layouts from 320 to 1440 pixels, all available live and reference tabs at 320 pixels, and the Sales and Purchase print views. The disposable PostgreSQL workspace passed the item picker and the Purchase receipt through Sales shipment workflow.

The follow-up adds overflow hints and keyboard scrolling to tables and gives record lists consistent pagination controls. The shared dialog preserves an in-progress save when a form blocks dismissal. Browser checks covered keyboard scrolling, page changes, a rejected save, focus return and the print views.

Coordinate the shared CSS and header with Omar before merging. This change is confined to the frontend.

## Purchase draft editing checkpoint

The combined local checkout is `C:\Projects\CoreBase-Purchase-Receiving` on `codex/purchase-receiving`. Draft items can be updated while the order is open and has no pending or approved request for its current revision. The browser sends the revision it reviewed when saving, requesting approval and confirming. Confirmation accepts older API callers that omit the revision, while approval of an edited order still requires a matching revision. The shared Sales controls retain their existing request contract.

The Purchase-only browser verified a two-tab edit conflict, preserved stale input, recovery from a lost edit response, stale confirmation rejection, and approval of a revised draft. The Sales-only regression verified confirmation and approval. A combined browser run loaded the four modules and verified that Purchase editing, confirmation and receipt left Inventory and Accounting records unchanged.

The workflow checkpoint `e25f4d0` passed the complete 1,013-test Python suite with real PostgreSQL. The `codex/workflow-check-dependencies` worktree updates the existing development pins for [MessagePack](https://github.com/advisories/GHSA-j586-36cw-2gc2) and [Minimatch](https://github.com/advisories/GHSA-g3hv-75wg-m249). That change is separate from the workflow implementation and the migration chain.

## Purchase receiving checkpoint

Local worktree `C:\Projects\CoreBase-Purchase-Receiving`, branch `codex/purchase-receiving`, follows the stock count checkpoint `2ebca2d`. A confirmed order accepts one full receipt with an optional delivery note. The list shows receipt status and the detail retains the history. Same-note retries return the saved receipt, and Purchase operates independently of stock and accounting. Migration `0021_purchase_order_receipts` preserves earlier order numbers and lines.

Verified locally with 67 targeted Python tests, 34 frontend tests, the production build, typing, lint and the migration check. The Purchase-only browser covered declining review, recovering a lost response, history, filters, read-only access, print and phone layout. See the [Purchase guide](../modules/purchase/README.md) for acceptance.

## Physical stock count checkpoint

Local worktree `C:\Projects\CoreBase-Stock-Counts`, branch `codex/inventory-stock-counts`, follows warehouse transfers and their event contract. The operator records one observed product quantity and reason. The server checks the ledger movement counter under the same lock as receipts, shipments and transfers. A discrepancy becomes one signed ledger entry, and a matching count records the observation. Same-key retries reopen the saved count.

Targeted PostgreSQL checks passed for exact adjustments, zero counts, safe retries, stale balances after net-zero movements, and a count waiting for an in-flight receipt. Upgrade and backup checks preserved the existing ledger. The Inventory-only browser passed the same recovery workflow and restricted reader checks on a phone viewport. A combined browser smoke test opened all four modules and confirmed that a Purchase order creates no stock or ledger entries. See the [Inventory guide](../modules/inventory/README.md) for operator setup and acceptance.

## Warehouse transfer checkpoint

Local worktree `C:\Projects\CoreBase-Stock-Control`, branch `codex/inventory-stock-control`, follows the Accounting checkpoint `6226471`. The transfer milestone adds one immutable document and two ledger entries per product. It checks available stock under the same transaction locks as shipping, restricts transfers to the same company and preserves the result on a same-key retry. Counted adjustments follow as a separate migration and checkpoint.

Targeted real PostgreSQL verification covers all-or-nothing changes, exact quantities, retries, audit and event counts, a transfer racing a shipment, upgrade of an existing ledger and backup restore. Inventory-only browser acceptance covers same-company choices, retry after a lost response, both balances, roles and mobile layout. Build, typing, lint and migration checks passed. See the [Inventory guide](../modules/inventory/README.md) for the transfer workflow and worker upgrade order.

## Accounting checkpoint

Local worktree `C:\Projects\CoreBase-Accounting`, branch `codex/accounting-journal`. It follows the local Inventory checkpoint `d740b31`. The standalone workspace covers account and journal setup, fiscal years and periods, balanced drafts, posting by a separate reviewer, and linked compensating reversals. The [Accounting guide](../modules/accounting/README.md) describes setup, access and the manual acceptance flow.

Local verification passed with 1,001 Python tests and 34 frontend tests, the production build, typing, lint and the team migration check. Accounting-only Chromium acceptance covered setup and account editing, large exact balances, recovery from lost draft and posting responses, a locked period, reversal date validation, links to both entries, restricted readers and phone layout. The disposable server was stopped.

## Inventory checkpoint

Local worktree `C:\Projects\CoreBase-Inventory`, branch `codex/inventory-stock`. The work builds on the local Purchase checkpoint `2c2356c`. Review Sales and Purchase first, then rebase the Inventory change on accepted main for its own review.

The standalone workspace supports product and warehouse setup, exact available stock, receipts, shipments and reversals. Movement numbering uses the warehouse company. Concurrent retries with the same key record stock once. The [Inventory guide](../modules/inventory/README.md) covers operator setup, permissions and shared changes. Transfers and counted adjustments remain separate increments.

Local verification passed with 1,001 Python tests, 34 frontend tests, the production build, typing, lint and the team migration check. Inventory-only Chromium acceptance covered setup, a lost receipt response and retry, exact balances, shipment reversal, restricted metadata and phone layout. The disposable server was stopped.

## Purchase checkpoint

Local worktree `C:\Projects\CoreBase-Purchase`, branch `codex/purchase-orders`. Main was fetched at `ef476d7`; the branch was then fast-forwarded to prerequisite Sales checkpoint `8f99847` so both workflows remain available. Review/merge Sales first, then rebase the Purchase-only commit on accepted main before publishing the separate Purchase milestone. No remote coordination message or PR has been sent. Environments and disposable database state are separate from the Sales checkout.

- [x] Define a small standalone draft-order create/read scope using existing Purchase APIs.
- [x] Add supplier lookup/registration, company selection, exact item totals, save/reopen and list filters.
- [x] Preserve item order in direct/RFQ-awarded orders with one forward migration.
- [x] Finish browser acceptance, full-suite verification and local checkpoint.
- [x] Add Purchase confirmation, order-scoped approvals and cancellation with stored-company numbering.
- [ ] Obtain independent review/remote CI and module acceptance before treating Purchase as complete.

## Sales checkpoint

The shared baseline is present on main at `ef476d7`. The first quotation slice is on `codex/sales-quotations`, created from fetched `origin/main`. Reuse the existing Sales services and lifecycle tests instead of duplicating a second Sales backend.

- [x] Record a small Sales scope and contract in `docs/modules/sales/README.md`.
- [ ] Add `apps/web/src/features/sales/` with order/quotation lists, filters, detail and create/edit screens, module-local styling and meaningful empty states.
- [x] Connect customer, currency, lines and total validation to the actual API; exact decimals stay exact.
- [x] Complete the agreed document lifecycle and actionable backend error handling.
- [x] Prove Sales works without CRM, Inventory or Accounting selected; gate optional connectors separately.
- [x] Verify permissions, tenant isolation, retry/concurrent changes and relevant database invariants.
- [ ] Check keyboard/phone workflows, CI, module guide and acceptance evidence; request Omar's review.

### Quotation create/read slice — 2026-11-08

The baseline is present on main at `ef476d7`. Local branch `codex/sales-quotations` adds a simple Sales quotation list, customer search/create, line entry, exact totals and saved detail. The guiding constraint is to keep CoreBase as simple as possible. Existing Sales/Foundation APIs are reused, with no dependency or migration. Orders remain a read-only list; editing, conversion and confirmation are separate increments. The broader mission boxes above remain open until those increments are accepted.

Shared touchpoint: the minimal Sales entry in `App.tsx`; scope and coordination are recorded in the module guide. No remote issue/PR, push, CI status or teammate review is claimed by this local slice.

Verified locally: production build, TypeScript, ESLint, Prettier, Ruff, strict Mypy and migration-history checks; 29 frontend tests pass. The full Python/PostgreSQL run passed 922 tests and found an order-dependent assertion in the new test; the assertion now checks both items by product code, and the corrected test passes separately (923 passing cases across those runs). Headless Chromium against a disposable Sales-only database verified create/save/refresh/reopen, exact multi-line totals, field validation, keyboard focus, 390px layout and uncertain-save protection. Test server/database were stopped afterward. A fresh single all-green full-suite run and remote CI are not claimed.

### Quotation editing increment — 2026-11-08

Continues on `codex/sales-quotations` without discarding the create/read work. Open quotations reuse the same form for customer/currency/line edits. PATCH checks the loaded version, preserves drafts on conflict and records updates atomically with audit/outbox data. Converted quotations remain read-only; conversion and editing take the same parent lock. One new forward migration, `0016_sales_quote_versions`, follows the fetched main head 0015; historical revisions are unchanged. Current-head assertions in migration/restore tests are advanced accordingly. No new runtime dependency, UI framework or sibling-module requirement.

Shared migration sequencing and minimal App integration are explicit in the Sales guide. Verified locally: 928 Python tests pass in one full run with real PostgreSQL, including upgrade of existing quotations, concurrent editors, edit/conversion races and restore. All 29 frontend tests, production build, TypeScript, ESLint, Ruff, strict Mypy, Prettier and team/migration checks pass. Headless Chromium verified populated editing, exact totals, save/refresh, two-tab conflict with draft preservation, explicit discard/reload, cancel, uncertain PATCH, keyboard focus, phone layout and converted read-only UI. Disposable browser/server/database were stopped. Existing upstream deprecation warnings remain. No remote issue, push, PR, review, CI or production deployment is implied.

### Quotation-to-draft-order increment — 2026-11-08

Adds the reviewed-version conversion endpoint and a small company-selection form, plus draft order details and source links. Customer/currency/items are derived on the server. Existing conversion markers make identical/concurrent retries return the same order; no extra table, migration, permission or dependency. The order is unconfirmed and unnumbered; confirmation and its company-numbering fix remain separate.

Shared touchpoints are explicit in the Sales guide: the optional record URL segment in App navigation and a bounded `company_id` filter on the company-list API. All Sales-only behavior remains independently selectable. Verified locally: 936 Python/PostgreSQL tests and 30 frontend tests pass; production build, typing, lint, formatting and migration-history checks pass. Browser acceptance covers zero/single/multiple-company states, stale quotation rejection, exact copied data, a committed-but-lost conversion response whose retry reopens the same single order, direct order URLs/refresh/source links, read-only account, phone layout and keyboard table scrolling. Screenshots were inspected and the disposable server/database stopped. Existing upstream warnings remain. No remote issue, push, review, CI or production deployment is implied.

### Order confirmation increment — 2026-11-08

Fixes confirmation's company-numbering mismatch: the order row is locked, its saved company is authoritative, and a mismatched legacy company override fails before allocation. The UI confirms an eligible draft with one action, then reloads its persisted number/status. Read-only readiness checks expose approval/numbering/item prerequisites. Missing `SO` numbering initializes on first successful use; existing/custom/disabled series retain their settings. Exact high-value approval checks remain mandatory, with already-approved requests resolved on the server and requester/decider separation preserved. Confirmation is atomic with audit/event data and serialized against repeated confirmation/cancellation. No new dependency, migration or shared Core implementation change.

The Sales guide records the changed default-series contract and its legacy gate update. New PostgreSQL tests cover counters/company scope, approval dust and wrong-action checks, permissions/isolation and real races. Browser acceptance passed for ordinary confirmation, approval-required/approved orders, read-only users, disabled numbering, empty orders, stale cancellation, lost response recovery and phone layout. Verified locally: all 945 Python/PostgreSQL tests and 30 frontend tests pass, along with production build, TypeScript, ESLint, Ruff, strict Mypy, formatting and team/migration-history checks. The temporary browser test server/database were stopped. The 25 existing deprecation warnings remain. No remote issue, push, review, CI or deployment is implied.

### Draft cancellation increment — 2026-11-08

Adds inline Cancel draft / Keep draft / Cancel order controls to draft details using the existing cancellation API. It shares the confirmation submission lock, requires reload after failed/uncertain responses and preserves source quotation conversion. Confirmed orders and read-only users expose no cancellation control. No backend, schema, dependency or shared implementation changes.

Browser acceptance passed for keep/cancel/refresh, disabled numbering, lost committed responses, stale confirmation, read-only access and phone layout; the screenshot was inspected. All 30 frontend tests, production build, TypeScript and targeted ESLint passed. All nine relevant PostgreSQL tests passed, including the confirmation/cancellation race. Formatting and diff checks passed; the disposable server/database were stopped. The prior full-suite result remains 945 passing tests; no full Python rerun was needed for this UI-only increment. No remote push, PR, CI or deployment is implied.

### Sales completion increment — 2026-11-08

Continues the simple quotation-first workflow with literal reference/item search, document status filters, stable display references, whole-order delivery and persisted lifecycle dates. High-value orders now request/reject/approve through the existing Core primitive in the same order screen; no new approval engine, permission or message sending. Request creation locks the order and reuses pending/approved requests; exact permissions, requester/decider separation and uncertain-write reload protection remain enforced. Print controls use the browser's dialog with a scoped paper layout, repeating item headers and exact totals. No new runtime dependency or sibling-module requirement.

Print acceptance exposed the old random item-order behavior. Forward migration 0017 adds positive/unique line positions after local 0016, preserving the old displayed order for existing data and input order for new create/edit/convert writes. Published migrations remain unchanged. Current-head assertions in migration/backup proofs advance to 0017. Operators must stop old workers during this upgrade and run the matching code afterward. The Sales guide records this deployment contract and the historical-order limitation.

Shared composition touchpoint: `packages/python/corebase_application/frontend.py` exposes only policy-allowed existing approval-read/request permissions to the workspace. Regression tests prove it grants no new authority. Core approval/numbering implementations, global navigation/design and lockfiles are unchanged by this increment.

Verified locally: all 965 Python tests pass in one full run, including real PostgreSQL migration/restore, ordering/constraints, approval and race checks; 25 existing deprecation warnings remain. All 30 frontend tests, production build, TypeScript, repository ESLint, Ruff, strict Mypy, team/migration-history checks and changed-file formatting pass. Repository-wide Prettier still flags 45 unchanged documentation files, with no overlap with this milestone; unrelated documentation was not reformatted. Two historical-integrity checks first ran without Git on PATH; the corrected full run passes them.

Browser acceptance passes for search/status/pagination, delivery, request/reject/re-request/approve, draft cancellation, readers, uncertain responses and phone layout. Print QA verifies all 200 entered lines in order across eight pages, full document references, maximum numeric precision and an exact-fraction order on one page; rendered layouts were inspected. Temporary browser servers/databases were stopped. This is a local Sales checkpoint; no push, remote PR, teammate review, remote CI or deployment is implied. The broader screen/review mission boxes remain open for acceptance and the intentionally quotation-first order workflow.

### Purchase draft-order increment — 2026-11-08

Adds module-local Purchase order list, supplier search/registration, company selection, exact line entry and saved read-only detail URLs. Creation uses the existing standalone PO API and allocates no document number. Supplier/company lookups remain bounded; supplier names require vendor-read and company names tenancy-read. A read-only order remains accessible without those directory permissions. Unknown supplier/order responses preserve the form and block another create until records are checked. No new runtime dependency or required sibling module.

Forward migration 0018 follows the Sales prerequisite 0017, adding positive/unique line positions to Purchase RFQ/PO lines. It preserves previous displayed order across existing tenants and input/source order for new standalone/awarded orders. Old application workers must be stopped for upgrade. Published revisions are unchanged; current-head/restore proofs advance to 0018. Active supplier selection and new order/RFQ writes reject either a deactivated vendor anchor or a deactivated underlying Foundation party.

Shared coordination surface: a minimal Purchase workspace entry/generic-fetch bypass in `App.tsx`; unchanged decimal functions extracted to lower-level `apps/web/src/money.ts`, with a compatible Sales facade; migration 0018 and current-head assertions. Purchase imports the shared primitive rather than Sales implementations. Dependency manifests, lockfiles, global design/navigation definitions and Core policy/approval implementations are unchanged.

Verified locally: all 972 Python tests pass in one full run with real PostgreSQL; 25 existing deprecation warnings remain. All 33 frontend tests, production build, TypeScript, repository ESLint, Ruff, strict Mypy, changed-file formatting and team/migration-history checks pass. The existing repository-wide formatting debt in 45 unchanged documentation files remains outside this module increment. The new isolated environment required unpacking the installed PostgreSQL test archive and creating the parent test-data directory; skipped/environment-failing runs are not counted as passing validation.

Browser acceptance passes for inline supplier registration, validation/focus, exact totals and item order, save/refresh/reopen, literal search/status/filtered pagination, supplier and company pages, single/multiple/absent company states, currency defaults and preservation during a slow load, exact read/create/directory permissions, uncertain supplier/order response recovery, keyboard table scrolling and 390px layout. Screenshots were inspected and the disposable browser server/database stopped. No push, remote PR, remote CI, review or deployment is implied.

### Purchase lifecycle and shared document controls — 2026-11-09

Confirmed orders use their stored company under a row lock. Conflicting legacy overrides fail before numbering. Missing PO series initializes on successful first use; custom/disabled series are preserved. Exact approvals are resolved server-side and requested/decided through the existing Core primitive, with scoped subject/action/tenant and requester/decider separation. Cancellation stays draft-only. Missing items and inactive supplier/party states block confirmation without blocking cancellation. No new schema migration or runtime dependency.

Shared coordination: lower-level `draft-order-actions.tsx`, `approval-controls.tsx`, `document-actions.css` and `document-print.css` replace duplicated UI behavior; Sales keeps a small confirmation facade and its own adapter. Both modules use exact decimal-string display without rounding, and paper layouts hide internal actions and repeat headers. Purchase gains print and saved lifecycle dates. Core approval/numbering implementations, global design and role bootstrap are unchanged.

Verified: 991 Python tests pass in a full real-PostgreSQL run, including stored/custom/default/disabled numbering, legacy empty orders, inactive suppliers, approval dust and wrong action, exact permissions/isolation, repeat/concurrent confirmation, confirmation/cancellation races and concurrent first-use series. All 34 frontend tests, build, TypeScript, repository ESLint, Ruff, strict Mypy and changed-file formatting pass. Existing 25 Python deprecation warnings and unrelated formatting debt in 45 unchanged documentation files remain.

Purchase browser acceptance covers confirmation/cancellation, self-approval exclusion, rejection/re-request/approval, inactive supplier, disabled series, lost responses, readers and phone layout. Sales confirmation/approval/cancellation/lost-response/phone regressions pass after extraction. Print checks verify 200 Sales lines across eight pages, exact fractional Sales totals and a high-value Purchase draft with no write/approval controls on paper; rendered layouts were inspected. Disposable test servers/databases were stopped. Local checkpoints only; no remote PR, CI, review, message or deployment is implied.

### Inventory reorder points — 2026-11-09

Inventory managers can look up, set, edit and remove a threshold by selecting a warehouse and product. Inactive items remain selectable for policy cleanup. The browser preserves exact decimal strings and reloads the saved policy after an uncertain write. The pair lookup uses the existing reorder-manage permission and tenant isolation. The screen also requires the catalog and warehouse read grants. Threshold writes reuse the audited service, with the same stock-event behavior and no migration.

The shared API client adds explicit PUT and DELETE methods. The remaining implementation stays within Inventory. The Inventory-only browser run passed exact numeric entry, rejected precision overflow, keyboard submission, lost-response recovery, inactive product cleanup, restricted direct links and 390px layout. The Inventory Python gates passed all 58 tests, including the cross-tenant lookup and archived-product removal checks. The browser acceptance server and its temporary database were stopped.

### Purchase delivery to Inventory — 2026-11-09

After recording a full supplier delivery, authorized operators can explicitly add it to a warehouse in the order's company. The adapter matches active Inventory products by exact code and stock unit and combines repeated lines with exact arithmetic. Purchase and Inventory remain independently usable. The versioned receipt identity and transaction lock prevent a second handoff for the same order across operators, retries and reversals. Standalone receipts remain independent. The browser explains when to use the handoff and recovers an uncertain result by looking up the saved receipt.

Shared coordination covers the optional composition router, a trusted internal Inventory receipt identity, workspace activation passed through `App.tsx`, and reuse of the Inventory catalog picker. No migration or dependency change. Browser checks passed for combined handoff and reversal, lost-response recovery, matching errors, read-only history, keyboard and phone layout, plus Purchase-only receiving and Inventory-only reorder management. The disposable QA servers and databases were stopped.

Verified 172 Python tests with real PostgreSQL, including concurrent operators, tenant isolation, consent revocation, exact quantities and one audit entry and event for the handoff. All 34 frontend tests, build, lint, strict typing, module boundaries and migration-history checks passed.

### Sales dispatch from Inventory — 2026-11-09

Confirmed Sales orders can explicitly create a whole-order Inventory shipment from a warehouse in the order's company. The adapter matches exact codes and units, combines repeated items, and uses the existing stock availability, numbering, ledger and event checks. Recording customer delivery remains a separate Sales action. A durable identity preserves shipment history and protects retries across users, after delivery and after reversal. Standalone movements remain independent.

Shared coordination covers the optional composition router, reuse of the Purchase handoff matching and browser form, and an internal Inventory shipment identity. No migration or dependency change. Both handoff tests passed on PostgreSQL, including concurrent operators, a multi-item shortage, exact ledger quantities, permissions and tenant isolation. The Sales and Purchase browser checks covered lost responses and reversals. The Sales check also covered separate delivery, print and phone layout. All 34 frontend tests and the production build passed.

### Inventory items on Sales and Purchase drafts — 2026-11-09

New and edited Sales quotations and Purchase drafts can copy the code and stock unit of an active Inventory product. The picker reuses bounded catalog search and requires both Inventory activation and the catalog read grant. It fills an untouched line first or adds a line without overwriting entered items. Quantity and price remain editable. This increment uses the existing catalog and document APIs.

All 36 frontend tests, build, lint and changed-file formatting passed. Browser checks covered new and edited documents, literal keyboard search, archived products, exact saved codes and units, focus and phone layout. A combined browser run confirmed and received a purchase, added both products to stock, converted and confirmed the quotation, shipped both products and recorded delivery. The warehouse balances returned to exactly zero.

### Accounting account balances — 2026-11-09

The Accounting workspace shows company-scoped posted debits, credits and net balances by account through a selected date. The API pages the chart before aggregating its posted lines and returns exact decimal strings. Historical reports keep the original and compensating entry on their own dates. Account and entry read grants authorize the API, and the browser uses tenancy read for named company selection. This is a module-local read feature with no migration or dependency change.

All 25 targeted Accounting Python tests passed with real PostgreSQL, including exact totals, draft exclusion, dated reversals, authorization, paging and tenant and company isolation. All 36 frontend tests, the production build, lint, strict typing, team and boundary checks passed. Standalone browser checks verified date changes, pagination, company selection, restricted direct links and the mobile table. The temporary browser server and database were stopped.

### Supplier requests for quotation — 2026-11-09

Purchase now has a request list, creation form and saved detail. Buyers can enter optional target prices, record that a request was sent outside the app, cancel it or turn it into a draft order with the supplier's actual prices. The award endpoint takes the supplier, currency and ordered items from the saved request, reuses the transactional award guard, and keeps the request and draft linked both ways. The existing target-price award API stays available. No migration or dependency change. The shared App edit passes the optional Purchase record segment through for request deep links.

All 79 targeted Purchase tests passed on real PostgreSQL, including exact prices, missing permission, concurrent awards and unchanged target-price behavior. All 37 frontend tests, production build, lint, strict typing, migration history and boundary checks passed. Standalone browser checks covered RFQ creation, sending status, cancellation, restricted readers, lost-award recovery, phone layout and the existing receipt workflow.

### Accounting balance activity — 2026-11-09

Select an account in Balances to see the posted lines that make up the total, then open the full journal entry. Returning from the entry keeps the account, date and page. Both queries use the same posting and accounting-date rules, including the original and compensating lines. The read path keeps company, tenant and account scope and uses the existing account and entry permissions. No migration or dependency change.

All 25 focused Python tests with real PostgreSQL and 37 frontend tests passed. The build, lint, strict typing, migration history and boundary checks passed. The standalone browser covered exact amounts, dated reversals, drill-down and return navigation, permissions and phone layout.

### Inventory stock activity — 2026-11-09

Stock rows open the exact signed movement history for one product and warehouse, newest first. Receipts, shipments, reversals, transfers and stock count adjustments use the existing ledger. Links to source documents require their own read grants. Warehouse-only readers retain the same history access with product details restricted. The ledger's default ordering is preserved for existing callers. No migration or dependency change.

All 59 focused Python tests with real PostgreSQL and 37 frontend tests passed. Browser acceptance covered exact quantities, source links, count adjustments, reversals, returning to stock, keyboard and phone layout, and a warehouse-only user with no catalog requests.

### Sales draft editing — 2026-11-09

Sales draft order items can be edited before confirmation. The Sales quotation and order forms share the line editor. The source quotation stays intact. Draft version and approval binding reject stale review and prevent approvals from being prepared for a guessed future version. Migration 0023 gives existing orders version one and preserves legacy approvals for that version. Old Sales workers must stop for the upgrade.

127 focused Sales, migration and restore tests passed on PostgreSQL after fixing the parameter cast. The 19 approval and confirmation tests passed again after the browser contract added the approval response version. All 37 frontend tests, build, lint, typing, team and boundary checks passed. Browser acceptance covered a two-tab conflict, exact prices, a lost save, a separate approver and confirmation of the reviewed revision.

### Sales customer prices — 2026-11-09

The Prices tab lists current exact prices for the selected customer. Price managers can add or replace a price. Concurrent writes to the same customer and product serialize, so the audit and event describe the row each write actually saved. Quotation and draft-order editors can explicitly copy a saved price when the currency matches. No migration or dependency change for this checkpoint.

Five focused PostgreSQL tests and all 37 frontend tests passed. Production build, lint, strict typing, migration-history and boundary checks passed. Browser acceptance verified exact values, literal search, a lost price-save response, quotation entry, currency mismatch, a denied direct link and phone layout.

### Sales price retirement — 2026-11-09

An explicit archive action removes the selected price record from future lookups while retaining its history. The action is retry-safe and matches the original record by ID, so a newer price survives an archive started from a stale screen. Saved document prices remain intact. Pricing manage gates the write and the archive records audit and event entries. No migration or dependency change for this checkpoint.

The five focused PostgreSQL tests, 37 frontend tests, production build, lint and strict typing passed. Browser checks covered keeping or archiving a price and preservation of the price already saved on a quotation.

## Inventory stock by product

Stock now has warehouse and product views. The product view uses the catalog picker, displays exact on-hand balances per warehouse, and opens the existing movement history from each row. Zero balances and inactive records stay visible when there is ledger history. Both catalog and warehouse read access are required. The mobile browser check covered selection, exact balances, movement drill-down, returning to results and the warehouse-only role.

The full Python suite passed 1,028 tests with 25 deprecation warnings. All 37 frontend tests, the production build, lint, typing and the team check passed.

## Inventory movement history filters

Stock activity now filters receipts, shipments, transfers and stock count adjustments before pagination. Receipts and shipments include their reversals. The same control serves both stock views, and source-document access uses the existing grants.

All 46 Inventory PostgreSQL tests, 37 frontend tests, lint, typing, production build and team checks passed. The Inventory-only browser check covered all movement types, reversals, empty results, source-link permissions and phone layout.

## Inventory stock activity dates

Stock activity now supports an optional date range alongside movement type. The browser converts the selected local calendar days to timezone-aware ledger bounds. The server applies the bounds before pagination and the end date includes the full local day. Clearing the dates keeps the movement type.

All 47 Inventory PostgreSQL tests and 37 frontend tests passed. The phone-width browser check covered a same-day range, a 23-hour daylight saving day, combined filters, an invalid range and clearing dates. The production build, lint, typing and team checks passed.

## Product stock links and document filters

Products now opens the existing stock-by-product report directly. Both entry paths use the same shareable URL and require catalog and warehouse read access. An unavailable product link offers a way back to product selection.

Accounting Entries can filter by a selected company's journal, alongside reference, date and status. Purchase orders can filter by an active or archived supplier alongside reference, item and status. Named supplier and journal pickers use the existing read grants. The standalone browser checks covered the permission boundaries, combined filters, archived supplier history and product link recovery.

The combined build passed all 1,031 Python tests with 25 deprecation warnings, 37 frontend tests, and the browser workflow from purchase receipt through sales shipment and delivery. The two test products returned to zero stock exactly.

## Bilingual workspace and guided practice

The profile Settings page offers English and Azerbaijani. The preference stays in the browser. The launcher, section headings, common workflow controls and the six-module beginner guide use the selected language. Remaining strings fall back to English.

The beginner guide pairs CRM, Sales, Purchase, Inventory, Accounting and Projects with one short exercise each. Every module has a first-steps panel. The guide includes direct links and stores exercise completion locally.

The local practice launcher creates a separate database, registers the selected modules and seeds sample records through their normal APIs. It includes warehouse stock, a sale, a supplier order and request, a CRM deal, project tasks, and both draft and posted accounting entries. A restricted reviewer account supports the posting exercise. The phone-width browser check covered both languages, reload persistence, all six sample screens and reviewer access.

All six exercises ran against a disposable copy, including a receipt and shipment that took stock from 12 to 17 to 15, and posting as the separate reviewer. The original practice records are ready to use.

The full Python suite passed 1,031 tests with 25 deprecation warnings. All 37 frontend tests, the production build, lint, typing and team checks passed.

## Maintenance and Purchase navigation

Maintenance is a standalone module for registering equipment and tracking corrective work through Reported, In progress and Repaired. Module selection, tenant consent and separate read/manage grants apply. Equipment and request creation accept retry keys. The API audits accepted writes and checks the expected status before applying a transition.

Purchase preserves its order list search, supplier, status and page when returning from an order. The local Maintenance practice preview uses a separate database and includes a printer repair to try. The standalone mobile browser check verified creation, lost-response recovery, completion, filtering and reader access. The PostgreSQL lifecycle and isolation checks and all 37 frontend tests passed.

Shared review covers module composition and settings, the permission bootstrap, navigation, and the forward migration from the current local chain.

The full Python suite passed 1,035 tests with 25 deprecation warnings. The combined practice preview passed the English and Azerbaijani browser check across all seven enabled modules.

## Maintenance equipment history

Equipment now opens a shareable repair history with dates, status and search. Report a problem there to reuse the equipment selection. Repair details link back to the equipment record. The API uses the equipment ID to filter before pagination, including when two records share a name.

All 12 Maintenance and composition PostgreSQL checks and all 37 frontend tests passed. The mobile browser check covered identical names, direct reporting, reloading the history URL and read-only access. The practice preview uses the existing practice database.

## Fleet

Fleet adds a standalone vehicle register and append-only whole-kilometer readings. Tenant activation and separate read/manage grants apply. The API serializes writes per vehicle, rejects lower or duplicate readings, and recovers a saved reading by request key.

The phone-width browser check covered vehicle creation, lower readings, a lost save response, concurrent duplicates and reader access. Fleet is visible in the separate practice launcher with a sample delivery van. The targeted Fleet, composition, architecture and migration checks and all 37 frontend tests passed.

## Fleet service history

Vehicle details now offer Services alongside Odometer. A service stores its calendar date, work performed and optional notes, with an audited retry-safe save. The history is paginated by service date. Service writes leave the odometer history intact.

All 20 targeted Python checks and 37 frontend tests passed. The phone-width browser check verified calendar dates in a non-UTC timezone, a lost-response retry, reader access and the sample service. The practice workspace uses a separate database for the new migration.

## Fleet vehicle archiving

Fleet can archive and restore vehicles while retaining both histories. The list defaults to active vehicles and offers Archived and All vehicles views. Archive changes and new history writes share a transaction lock. An archived vehicle can still return an earlier successful save by request key.

All 20 targeted Python checks and 37 frontend tests passed. The phone-width browser check covered archive, history, list navigation, restore and recording again. The updated practice database includes a retired pickup.

## Fleet service filters and repair follow-ups

Fleet Services now searches descriptions and notes with optional inclusive date bounds. Maintenance can reopen a repaired request. Versioned transitions reject retries from an earlier repair cycle, and the migration preserves the stage of existing requests.

All 22 targeted Python checks and 37 frontend tests passed. The mobile browser check covered Fleet filters, reopen and reclose, stale writes and reader access. A dedicated upgrade check verified all three preexisting repair stages.

## Fleet services list and urgent repairs

Fleet Services now searches across vehicles and links each row to the relevant history, including archived vehicles. Maintenance supports normal and urgent priorities. The main queue places urgent open repairs first, and per-equipment history stays chronological.

All 22 targeted Python checks and 37 frontend tests passed. The mobile browser checks covered service links, archived history, urgent creation and ordering, and all eight practice modules in both languages.

## Fleet corrections and repair reprioritization

Fleet can correct an active vehicle's name and registration plate on the existing record. Maintenance can switch an existing repair between Normal and Urgent. Both actions require the module's manage grant and write an audit event. A retry with the original repair creation key still recovers the same request after a priority change.

The practice build runs on port 8024 with separate database state. The 22 focused PostgreSQL tests, 37 frontend tests, and mobile browser checks for both changes and both languages passed.

## Fleet drivers and equipment moves

Fleet stores an optional current driver name on each vehicle and includes it in vehicle search. Existing vehicle edits that omit the driver retain its current value. Maintenance supports name and location edits and location search. The equipment ID and linked repairs stay together, and an original equipment creation key still recovers the edited record.

The separate practice workspace on port 8025 includes a sample driver and bilingual guide tips for driver and location search. The 99 PostgreSQL tests, 37 frontend tests, and mobile browser checks for both workflows and both languages passed.

## Fleet service dates and repair schedules

Fleet stores the next service date on the vehicle and filters Vehicles by an inclusive cutoff. Maintenance stores a scheduled day on the repair request and filters open scheduled work by an inclusive cutoff. Existing records may have no date. Both workflows support clearing the date, reject conflicting edits, and preserve the record history.

The separate practice workspace on port 8026 includes a scheduled delivery van service and a scheduled printer repair. The 99 targeted PostgreSQL tests, 37 frontend tests, and mobile browser checks passed, including date display west of UTC and Azerbaijani controls.

## Azerbaijani interface and templates

The language setting covers the business workspaces, design previews, role labels, accessible controls, inline validation, reports, and printable Sales and Purchase documents. The server-rendered administration pages share the browser preference. Recovery and invitation emails use the request language, and Azerbaijani links open the matching reset form. Customer import offers a template in the active language and accepts both sets of column names.

The separate practice workspace on port 8027 includes the updated interface. The 39 frontend and 57 targeted Python tests passed. Browser checks covered the main modules and previews at phone width, print layouts, CSV download and validation, the administration shell, reset links, and the English Fleet and Maintenance workflows.

## Preventive maintenance and Fleet service providers

Maintenance can plan a dated preventive job from the queue or an equipment record. Work type and date filters distinguish planned jobs from repairs, and an original save key recovers the same request after rescheduling. Fleet service logs accept an optional provider name that can be searched in both history views.

The separate practice workspace on port 8028 includes a planned printer task and a garage entry. The 99 targeted PostgreSQL tests, 39 frontend tests, and mobile browser checks passed, including Azerbaijani controls and both language settings across the eight practice modules.

## Maintenance schedule and Fleet service mileage

Schedule lists dated open repairs and preventive work with the earliest day first. Completed work remains in the request list and equipment history. Fleet service entries can hold the mileage at the time of work, independently of the vehicle's current odometer.

The separate practice workspace on port 8029 shows a dated printer repair and a preventive job, plus an oil change recorded at 11,750 km. The 99 targeted PostgreSQL tests, 39 frontend tests, and mobile browser checks in English and Azerbaijani passed.

## Archived maintenance equipment

Maintenance can archive and restore equipment. The active list and new-request picker exclude archived records. Existing requests remain available for completion and the equipment retains its history. Creation and archival serialize on the equipment row, and retries can recover previously saved work.

The separate practice workspace on port 8030 includes a retired drill and its repair history. The 99 targeted PostgreSQL checks passed across the suites and Maintenance retest. All 39 frontend tests and the mobile checks in English and Azerbaijani passed.

## Maintenance schedule date range

Schedule supports optional start and end dates, including both boundaries. The API rejects inverted ranges. The form keeps the last valid results visible and offers a reset.

Both Maintenance PostgreSQL tests, all 39 frontend tests, and phone-width checks in English and Azerbaijani passed. The practice workspace runs on port 8031.

## Returning to the Maintenance schedule

The Schedule retains its applied dates, search, work type, priority, and page when opening a request and returning within Maintenance. The practice workspace runs on port 8032. The frontend build, lint, 39 frontend tests, and mobile browser checks passed.

## Maintenance release

Open repair and preventive requests can be cancelled with confirmation. Cancellation checks the displayed request version and retains the request in equipment history. The Schedule lists open work, so cancellation removes the request from that view.

## Following missions

1. Complete Purchase lifecycle/UI and independent acceptance.
2. Inventory workflow/UI, stock invariants and optional receipt/fulfillment contracts.
3. Accounting UI around existing period, balanced-journal, posting and reversal invariants.
4. Optional integration acceptance and a paid pilot for the modules actually ready.

Shared release/security fixes remain supported, but do not consume the module roadmap with unrelated infrastructure expansion. Do not implement Omar's HR/appointments/documents/expenses track from this chat unless the human team changes assignments.

## Completed setup

- Module ownership and end-to-end mission split documented.
- Local Git identity configured and team-workflow branch created.
- CODEOWNERS, PR checklist and migration-history checks prepared.
- Shared baseline from [PR #6](https://github.com/OmarAlizada/CoreBase/pull/6) is present in the fetched main history at `ef476d7`.

Remote baseline/branch protection status must be verified separately; files in a local checkout are not enforcement on GitHub.
