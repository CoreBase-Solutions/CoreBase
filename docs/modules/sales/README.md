# Sales: simple quotation-to-delivery workflow

Simplicity is the product constraint: one clear task per screen, existing services, and no new runtime dependency.

## Current slice

Open `/app/sales` to list quotations, choose **New quotation**, select an active customer, enter a currency and item lines, then save. The detail URL can be bookmarked or refreshed to reopen the persisted quotation. Open quotations offer **Edit quotation** and **Save changes**, using the same form.

Choose **Duplicate quotation** on an open or converted quotation to prefill a new form with its currency, items, quantities and exact prices. An active customer carries over. Choose another customer if the original is archived or unavailable. The copy is created only when you choose **Save quotation**. This adapts Odoo's document-copy workflow to CoreBase's existing quotation form. [Odoo Sales copy behavior](https://github.com/odoo/odoo/blob/19.0/addons/sale/models/sale_order.py#L948-L962)

If a new quotation save loses its response, choose **Retry save** while the form is open. The same request creates or reopens one quotation. If the saved quotation has since been edited or converted, use **Check quotations** to find it in the list.

API clients can send a UUID in `Idempotency-Key` on `POST /api/v1/sales/quotes`. The key is scoped to the tenant and actor. A repeat with equivalent values recovers the original quotation while it is unchanged. A different body or a quotation that has since changed returns HTTP 409. Calls without a key keep the original create behavior.

Choose **Create draft order** to copy a reviewed quotation without re-entering its customer, currency or items. A single company is selected automatically; choose explicitly when there are several. If no company exists, an administrator can open the existing company setup screen. Success opens `/app/sales/order/{id}`. Orders can also be reopened from the paginated Orders list; order and quotation details link back to each other. Converted quotations are read-only. The order remains an unconfirmed, unnumbered draft.

An eligible draft order offers **Confirm order**. Confirmation assigns its company-specific order number and changes its status to Confirmed. The readiness check explains approval requirements, disabled numbering or an empty order before enabling the action. Read-only users have no confirmation controls.

Customers come directly from Business Foundation; CRM, Inventory, Purchase, Helpdesk and Accounting are not required. Users with Foundation customer-manage permission can create a customer inside the quotation form. That customer is saved separately, even if the quotation is cancelled.

Quantity defaults to 1 and unit to `each`. Quantity and unit price must be positive decimal strings with at most 14 whole and 6 decimal digits. Line multiplication and document sums use BigInt arithmetic with 12 decimal places; even fractions below one cent remain exact. No dependency is added for money arithmetic. The server validates every submitted value again.

Currency remains visible. It defaults only when the user can read companies and exactly one company with a valid currency exists. Otherwise the user enters an explicit three-letter code. This does not implement a currency catalogue or tax calculation.

## Permissions and installation

Select `sales` in `COREBASE_MODULES`, apply the migration chain through `0017_sales_line_positions`, and register/available/install/consent/enable `SALES_MANIFEST` through the platform module APIs. Build the frontend using `pnpm build:web` and run the normal Python application. A Foundation-only deployment does not expose the Sales API.

Migration 0016 adds one positive integer version column with default 1, preserving existing quotations and lines. Apply it before running this application version. It follows 0015; published migrations are unchanged. Migration 0017 adds positive, unique line positions to quotations and orders. It preserves existing rows in the previous created-at/ID read order across every tenant; the original historical entry order cannot be recovered. New/create/edit/convert operations preserve list order thereafter. Stop old application workers while applying 0017, then start the matching application version: old writers do not populate positions. No runtime dependency is added.

- Quotation list/detail: `corebase.sales.quote.read`.
- New/edit quotation form: quote-read plus `corebase.sales.quote.manage` and `corebase.foundation.parties.read`.
- Inline customer creation: additionally `corebase.foundation.parties.manage`.
- Orders list/detail: `corebase.sales.order.read`.
- Confirmation UI/readiness: order-read and `corebase.sales.order.manage`. The existing confirmation POST continues to require order-manage; it remains protected by module activation/consent and tenant isolation.
- Order approval UI/status: order-read, order-manage and `corebase.approvals.read`. Requesting additionally requires `corebase.approvals.request`. Decisions use the existing Core approval endpoint and require the permission demanded by the request; the requester cannot decide it.
- Conversion API: quote-read, order-read and `corebase.sales.order.manage` are all required.
- Conversion UI additionally requires `corebase.tenancy.read` and `corebase.foundation.parties.read` for company/customer lookup. Quote-manage is not required to convert a quotation.
- Reading a quotation without Foundation party-read permission keeps the document accessible but hides customer details. The backend remains the authorization boundary.

The development launcher currently activates CRM/Helpdesk/Projects; it does not silently grant Sales access. Provision Sales explicitly for the chosen development tenant. Use a separate state directory/database for each developer and branch.

## Scope limits

There is no send/email, acceptance tracking, tax calculation, invoice, payment, partial delivery or automatic stock/accounting movement. Approval controls apply only to the current order; there is no general approval inbox or workflow designer. The existing order/quote backend is reused, not replaced.

## Confirmation and numbering

`GET /api/v1/sales/orders/{id}/confirmation` is a read-only readiness check for order managers who can read the order. It returns `has_items`, `approval_required`, `approval_available` and `numbering_available`, without exposing approval IDs or changing counters/configuration. Confirmation revalidates these conditions; the readiness result is not authorization.

`POST /api/v1/sales/orders/{id}/confirm` accepts `{}`. The server locks the saved order and derives its company. The optional legacy `company_id` is accepted only when it matches; a mismatch returns 409 before allocating any number. Missing orders return 404. Confirmed, delivered or cancelled orders cannot be confirmed again. Empty orders are rejected.

The first successful confirmation initializes a missing `SO` series with prefix `SO` for that company. An existing prefix, year scope and counter are preserved. Explicitly disabled numbering remains disabled; confirmation does not re-enable it. Number allocation, order status/number, audit and event commit together. Audit/event payloads record the stored company. Concurrent confirmation attempts allocate one number; a confirmation/cancellation race has one winner.

Approval decisions continue through the existing platform APIs. Above the backend's existing exact-total threshold, confirmation requires an approved request for this tenant, this `sales.order` subject and the exact order-manage action. A supplied `approval_request_id` is validated; otherwise the server finds an already-approved request. Pending, rejected, wrong-subject or wrong-action requests cannot authorize confirmation. Requester/decider separation remains enforced by the platform approval service. The UI uses the server's readiness result rather than rounded totals to determine whether approval is needed.

After a failed or ambiguous confirmation response, the action is disabled until **Reload order** checks persisted status. A repeated confirmation returns a conflict rather than allocating another number. Confirmation does not mark an order delivered; fulfillment and invoicing remain separate workflows. No new migration or dependency is added for confirmation.

## Draft cancellation

Draft order details expose **Cancel draft** only with order-manage permission. An inline confirmation offers **Keep draft** or **Cancel order**, explains that cancellation cannot be undone and that source quotations remain converted. Confirmation and cancellation share a submission lock. Cancellation remains available when approval, empty items or disabled numbering prevent confirmation.

The UI reuses `POST /api/v1/sales/orders/{id}/cancel` (204). Only open orders can be cancelled; confirmed/delivered orders require their separate reversal workflow. The existing transactional status update, audit and event behavior is unchanged. A failed or ambiguous response disables further writes until **Reload order** checks saved status. Cancellation preserves order lines and source links, allocates no order number and does not reopen a quotation. Read-only users see no cancellation controls. No migration, dependency or shared implementation change is added.

## Finding and printing documents

Quotation and order lists offer **Search reference or item**, **Status**, **Search** and **Clear filters**. Search is a case-insensitive literal substring of the document UUID/reference or item code; orders also match their saved order number. It never searches customer names or bypasses Foundation read permissions. `%`, `_`, backslashes and quotes remain literal text. API `q` is limited to 200 characters; `status` accepts only that document's states (`open` is Draft for orders). Filters run before limit/offset and stable creation-time/ID ordering. Changing a filter or submitting a search resets pagination. No matching documents is distinct from an empty initial list or a request failure. Filters currently reset when leaving the list. Short references are stable display hints; full UUID URLs remain authoritative.

**Print quotation** and **Print order** open the browser's print/save-PDF dialog. The print layout includes persisted customer/company information available to the user's role, status, dates, items, exact totals and currency. Navigation, write controls and approval details are hidden; table headers repeat across pages. It adds no PDF service or runtime dependency. These are simple document copies, without tax, address, invoice or localization rules. Print settings such as browser headers/footers are controlled by the user.

## Reuse customer prices

Open **Prices**, select a customer, and search for a product code. Price managers can set or update that customer's price. Each update saves a new price record and keeps the previous record in history. The list shows the current price for each code and supports literal, case-insensitive search. The named customer picker requires party read, and the price list requires Sales pricing read.

Use **Set price** for a new product code and **Edit price** to change an existing one. If someone saves or archives the price first, use **Check saved prices** to review the current list. The rejected edit remains visible until you leave the form.

For API clients, `POST /api/v1/sales/prices` accepts an optional `expected_price_id`. Send the active row's ID to replace that row, or send `null` to require an unused code for that customer. A mismatch returns HTTP 409. Omitting the field keeps the original upsert behavior.

Open a saved price and choose **Archive price** when it no longer applies. Archiving removes that specific price from the current list and from future lookups. Existing quotations and orders retain their saved amounts. If a teammate has already replaced the price, the newer record remains available.

In a quotation or draft order, use **Use saved price** after entering the product code and currency. It copies the exact price for that customer and code when the currency matches. It changes only that item's unit price. Check that the saved price is suitable for the line's unit of measure. A different currency leaves the entered price untouched.

## Order approval and delivery

Use **Edit items** on a draft order to change products, quantities or prices before confirming. The customer, company, currency and source quotation stay attached. An edit advances the draft version. If another operator saves first, reload the order and review the saved items. Pending and approved requests lock the version they cover. A rejected request allows changes and a fresh review.

`PATCH /api/v1/sales/orders/{id}` accepts `expected_version` and the replacement `lines`. The browser supplies `expected_version` to approval requests and confirmation. Older calls that omit it apply to version one. Approval records without a version also apply to version one. Migration `0023_sales_draft_versions` preserves existing orders and lines and starts them at version one. Stop old Sales workers during the upgrade so every worker enforces the same version rules.

High-value draft orders offer request/approve/reject controls through the existing Core approval primitive. `GET /sales/orders/{id}/approval` scopes the latest relevant approval state to this tenant/order/action. `POST` with `{}` requests approval: it locks the order, rejects non-drafts or orders not exceeding the exact threshold, and reuses an existing pending/approved request. Concurrent/replayed requests therefore do not create duplicates. A rejected/cancelled request permits an explicit new request. Request creation is audited. The client cannot supply a subject, permission, tenant or requester. Decisions reuse `POST /approvals/{id}/decision`; all existing permission, separation-of-duties, state and audit checks remain. The UI hides self-decision controls. Failed or ambiguous approval writes require reloading before another write. No messages are sent to teammates automatically; they can open the same order URL.

A confirmed order offers **Mark delivered**, followed by **Not yet** or **Confirm delivery**. This records completion of the entire order, using the existing transactional delivery API. The number, lines and source link remain intact. It emits the existing delivery and inventory-handoff contract events; recording delivery itself never writes stock or accounting entries. Failed or uncertain responses require reload. Created, confirmed, delivered and cancelled dates appear on the order as applicable. Read-only users have no delivery controls.

### Ship from stock

When writing or editing a quotation, use **Add Inventory item** to copy an active product's code and stock unit. Enter quantity and price as usual. Manual item entry remains available for services and standalone Sales. The picker requires active Inventory and catalog read permission.

When dispatching a confirmed order, choose **Ship from stock**, select an active warehouse in the order's company, and confirm. Every order line must match an active Inventory product by exact code and stock unit. Repeated lines combine into one exact quantity per product. Inventory checks all available quantities in one transaction. If any item is unavailable, the entire shipment is rejected. Record **Mark delivered** when all items reach the customer.

Use the handoff for shipments that have yet to be entered in Inventory. Standalone Inventory shipments cannot be matched to earlier Sales orders. The order shows the linked Inventory shipment number and status, including after delivery. Choose **Check stock shipment** after a lost response. Reverse the shipment in Inventory when correcting the physical stock record. The Sales order retains the reversed shipment link, and any later stock correction uses the standalone Inventory workflow. Partial shipments are outside this workflow.

`GET` and `POST /api/v1/sales/orders/{id}/stock-shipment` are available when both modules are selected, active and consented. Both require Sales order read and Inventory shipment read. Posting additionally requires shipment manage, catalog read and warehouse read. The POST body accepts only `warehouse_id`. A new shipment requires a confirmed order. The stable identity is `UUID5(NAMESPACE_URL, "corebase.sales.stock-shipment.v1:{tenant_id}:{order_id}")`. A transaction lock serializes all retries against that identity. The first post returns 201. A retry with the same warehouse returns the stored shipment and its current status with 200, including after delivery or reversal. A different warehouse conflicts once posted. Stock, numbering, audit and Inventory events commit together. No schema migration is needed.

Acceptance: confirm an order for `3.000001` units with only `2` available and verify dispatch changes neither stock nor the order. Replenish, ship, drop the response and recover the shipment from the order. Verify one stock reduction and that the order remains confirmed until delivery is recorded. Reverse in Inventory, then verify the order retains the reversed link and a retry does not apply a second shipment.

## Quotation lifecycle

`POST /api/v1/sales/quotes/{id}/convert` accepts only `company_id` and `expected_version`. It locks the quotation and derives customer, currency, owner and lines on the server. A stale quotation returns 409 before creating anything. The first conversion returns 201. An identical retry for the same reviewed version and company returns 200 with the original order; the quote's existing one-to-one conversion marker makes concurrent/repeated attempts safe without another table or migration. Different company/version intents conflict. Existing `POST /sales/orders` clients retain their previous behavior; the UI uses the new reviewed-version endpoint.

If the conversion response is lost, the company choice remains fixed and **Try again** reopens the same order. There is no automatic retry. On a stale/conflicting quotation, **Reload quotation** loads the latest document for review. Cancelling conversion leaves stored data unchanged unless an already-sent request committed; reloading reveals its converted status and order link.

An edit can replace customer, currency and 1–200 item lines while a quotation is open. The API is `PATCH /api/v1/sales/quotes/{id}` with `expected_version`, `party_id`, `currency` and `lines`; other fields are forbidden. Read responses include `version`. Stale versions or converted quotations return 409. Missing quotations return 404, invalid payloads 422, and denied permissions 403. Existing owner/contact fields are preserved.

Editing locks the quotation, checks its status/version and saves header, replacement lines, incremented version, audit record and `sales.quote.updated` event in one transaction. Conversion acquires the same parent lock before copying lines and increments the version. Concurrent edit/convert operations therefore serialize; an already-converted quotation cannot be edited. Line order is stored explicitly, including replacement lines and copied order lines; it survives reload and conversion.

On a conflict, entered values stay visible and repeat save is disabled. **Discard edits and reload** explicitly abandons the draft and loads the latest quotation. Cancel leaves persisted data unchanged. A failed edit connection likewise requires reloading before another save.

Lists use 25 displayed rows plus one lookahead row. Customer search and document search/filtering are server-side and paginated. Customer names on lists are resolved with at most 25 bounded detail lookups. There are no invented overall counts.

Saving blocks repeated submissions while in flight. Validation/known client failures retain the form for correction. A connection failure or server error can have an ambiguous outcome: the form retains its values and disables another save, directing the user to check the quotation list. The quotation API does not yet provide durable create idempotency; this UI makes no exactly-once retry guarantee. There is no automatic retry of a create request.

## Verification and manual acceptance

Module-local frontend tests cover fractional/large totals, input bounds, exact permissions, creation affordances and order detail access. The real PostgreSQL test `tooling/python/pg_test_harness/tests/test_sales_quotation_workspace.py` verifies standalone Sales creation/reopen, exact persisted lines, invalid-write rejection, read-only users and cross-tenant isolation. `test_sales_quote_editing.py` covers version conflicts, atomic persistence/audit, exact permissions, tenant isolation, converted read-only enforcement, concurrent editors, edit/conversion races and upgrade of existing quotations. `test_sales_quote_conversion.py` covers reviewed-version conversion, exact source data, replay/concurrency, each required permission, module/tenant gates, company isolation and bounded company-ID lookup. `test_sales_order_confirmation.py` covers stored-company numbering, custom/default/disabled series, read-only readiness, exact approval thresholds and separation of duties, permissions/isolation, empty orders, concurrent confirmation, confirmation/cancellation races and concurrent first-use series setup. `test_sales_workspace_completion.py` covers literal search, filtered pagination, exact permissions/isolation and transactional/concurrent delivery. `test_sales_order_approvals.py` covers scoped request authority, replay/concurrency, rejection/re-request and the Core decision path. `test_sales_line_positions.py` covers 200-line ordering, edit/conversion/direct-order roundtrips, database constraints and upgrades across tenants. Existing composition gates cover module disablement and consent.

Manual acceptance:

1. Use a tenant with only Sales selected/activated and the required exact permissions.
2. Create a quotation with two items, currency USD, and line amounts `0.1 × 0.2` and `0.000001 × 0.000001`.
3. Verify the total is `0.020000000001 USD`, save, refresh and reopen the same quotation from the list.
4. Verify invalid inputs show field errors, keyboard focus reaches the fields/buttons, and the layout remains usable at 390px width.
5. Simulate a failed save connection: fields remain and repeat save is disabled until the user checks quotations.
6. Verify a reader cannot create and another tenant cannot retrieve the document.
7. Edit an open quotation, save and refresh. Open it in two browser tabs, edit both, and save one. The second save must show a conflict without losing the draft; explicitly discard/reload to see the winner.
8. Verify Cancel changes no persisted values. After conversion through the existing order API, the quotation must have no Edit action and PATCH must return 409.
9. Create a draft order through the UI, choose the intended company, and verify the customer, currency, lines and exact total. Refresh the order and navigate both source links. No order number or confirmation is created.
10. Change the quotation in another tab while conversion is open: creation must require reload/review. Simulate a response lost after conversion commits: retry must reopen the same order and leave only one order in the list.
11. Verify zero/single/multiple-company states and a read-only account. On a phone, keep numeric columns unbroken inside the horizontally scrollable item region; it also supports keyboard scrolling.
12. Confirm an eligible draft order, verify its company-bound `SO` number and Confirmed status, then refresh. A mismatched company supplied to the API must fail without changing either company's counter.
13. Verify an order exceeding the exact approval threshold is blocked until a different authorized user approves it through the existing platform APIs. Wrong-action approvals must not satisfy the requirement.
14. Verify disabled numbering and empty orders block confirmation. A lost response after commit must be resolved by reloading the same order, without another confirmation/number.

Shared coordination surface: `apps/web/src/App.tsx` gains one module entry, skips the old generic Sales fetch and supports the optional order-record URL segment. The edit increment adds forward migration 0016; stable line ordering adds forward migration 0017. Current-head expectations in migration/backup tests follow the new head; published revisions are unchanged. Conversion adds an optional `company_id` filter to the existing company-list API so order details can resolve one company without scanning/truncating a directory; permission and tenant isolation remain unchanged. Confirmation reuses Foundation numbering and platform approvals without changing their implementations. Approval UI adds only the existing approval-read/request permissions to the policy-filtered workspace response in `packages/python/corebase_application/frontend.py`; a regression test verifies no grants are invented. Its default-series behavior is reflected in the legacy Sales gate test; explicit disabled-series rejection has dedicated coverage. Sales services and screens stay inside Sales. No global navigation/design file or lockfile changes. The mission log records verification; remote CI and another developer's review must be checked separately.

Cancellation acceptance: choose Keep draft and verify no request is sent; cancel a draft and refresh; verify a reader sees no control, disabled numbering does not block cancellation, a stale confirmed order conflicts, and a committed-but-lost response reloads as Cancelled. Check phone layout and keyboard access.

Search/delivery acceptance: filter open/converted quotations and draft/confirmed/delivered/cancelled orders; search a literal percent sign and an order number; paginate filtered results and clear filters; verify readers retain their exact scope. Mark a confirmed order delivered, decline once, then confirm and refresh. Simulate a committed-but-lost response and reload without another handoff.

Approval/print acceptance: request approval for an order exceeding the exact threshold, verify self-approval is unavailable, reject as a second authorized user, request again, approve and confirm. Repeat with lost request/decision responses and read-only users. Print a 200-line quotation and fractional-total order: all lines and exact totals remain, headers repeat, navigation/actions are absent.
