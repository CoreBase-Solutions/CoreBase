# Purchase: simple draft orders

One task per screen and no new runtime dependency. Open `/app/purchase`, choose **New purchase order**, select a supplier and company, enter currency/items and save. The saved draft has a stable bookmarkable URL, `/app/purchase/{id}`, and reopens after refresh or from the order list.

Choose **Duplicate purchase order** on a saved order to review its supplier, company, currency and exact item lines in a new form. Pick a replacement if the supplier or company is unavailable. **Save draft order** creates a separate draft with its own lifecycle. The source request, order number, approvals and receipt history belong to the original. [Odoo Purchase copy behavior](https://github.com/odoo/odoo/blob/19.0/addons/purchase/models/purchase_order.py#L69-L110)

## Scope

Purchase provides supplier requests, draft order creation and line editing, supplier lookup and registration, company selection, exact totals and paginated discovery. Draft orders support confirmation, order-scoped approvals and cancellation. Confirmed orders support a full receipt record. Purchase runs independently of Inventory, Sales, CRM and Accounting.

## Request a supplier quote

Open **Requests for quotation** and create a request for one supplier. Enter a currency, the items and quantities, and any optional target prices. Send the request through your usual supplier channel, then use **Mark sent** to record it in CoreBase. Draft or sent requests can be cancelled, and they remain in the request list.

Search the request list by reference or item code and combine the search with **Status**. The search matches literal text regardless of case and filters before pagination. **Duplicate request for quotation** opens a new form with the available supplier, currency, item order and target prices, including blank prices. Save to create a separate draft. The original request keeps its status and award history. [Odoo Purchase model](https://github.com/odoo/odoo/blob/19.0/addons/purchase/models/purchase_order.py#L97-L110)

If a new request or standalone purchase order loses its save response, keep the form open and choose **Retry save**. It completes the same request or reopens the saved record. If the saved order has been edited in the meantime, use **Check orders** to find it.

API clients can send a UUID in `Idempotency-Key` when creating an RFQ or a standalone order. The key is scoped to the tenant, actor and document kind. Reusing it with changed input returns HTTP 409. The RFQ list accepts optional `q` and `status` using the existing read grant. These changes need no migration.

When the supplier responds, choose **Create draft purchase order**, select the company, and enter the supplier's actual price for each item. The server takes the supplier, currency, item order and quantities from the saved request. The new draft links back to it. You can open the linked draft from the awarded request. If the award response is lost, reload the request to check whether the order was created.

Request discovery requires RFQ read. Creation requires RFQ manage and supplier read for named selection. **Mark sent** and cancellation require RFQ manage. The award endpoint requires RFQ read and purchase order read/manage. The browser also needs tenancy read for the company picker. An award creates one draft and updates the request in the same transaction. The original request and target prices remain as saved. To correct a request before award, cancel it and create a replacement.

Acceptance: save a request with a blank target price, record it as sent, and award it with an exact fractional supplier price. Verify the request and draft link to one another and the actual price appears only on the draft. Lose the award response and reload the request to recover the same draft.

Supplier names come from Purchase's existing vendor projection on Foundation parties. **New supplier** uses the existing vendor registration API; the supplier is saved separately even when the order form is cancelled. A supplier must have both an active vendor anchor and active underlying party. Historical names remain readable under vendor-read permission. There is no duplicate local supplier-identity model.

A single company is selected automatically; multiple companies require a choice. Company pages are bounded. With no company, an administrator can open the existing company setup screen. Currency defaults only from a selected company's valid stored three-letter currency; otherwise it remains explicit. Typing a currency prevents a later company load from overwriting it. No currency conversion or tax calculation is implied.

Quantities and prices use positive decimal strings bounded by NUMERIC(20,6): at most 14 whole and 6 decimal digits. Totals use shared BigInt arithmetic at scale 12; fractions below one cent remain exact. The lower-level helper in `apps/web/src/money.ts` is reused by Sales through its existing import facade and by Purchase directly. Purchase never imports Sales business implementations.

## Permissions

- Order list/detail: `corebase.purchase.order.read`.
- New order screen: order-read, `corebase.purchase.order.manage`, `corebase.purchase.vendor.read`, `corebase.tenancy.read`.
- Confirmation/cancellation: order-read and order-manage. Approval status additionally needs `corebase.approvals.read`; requesting additionally needs `corebase.approvals.request`. Requesters cannot decide their own requests.
- New supplier: additionally `corebase.purchase.vendor.manage`; Foundation party-manage is not an extra requirement of the existing registration API.
- Supplier names on saved orders: vendor-read. Company names: tenancy-read. Otherwise those labels are restricted without preventing authorized order reads.
- Company setup link: `corebase.tenancy.manage`.

UI visibility grants nothing. Existing service/route policies, tenant RLS, module activation/consent and composite foreign keys remain authoritative. The order-create API retains its existing order-manage contract; additional UI permissions are for reading the resulting order and selecting related records safely.

## Search, pagination and failure handling

Order lists display 25 rows plus one lookahead row. **Search reference or item** matches literal case-insensitive substrings of UUID/reference, PO number or item code. Status filters accept Draft (`open`), Confirmed or Cancelled. Filtering runs before limit/offset with stable created-at/ID ordering. Search/filter changes reset pagination. Opening an order and returning keeps the current search, filters and page.

Choose **Filter by supplier** to narrow orders to one supplier. The picker requires vendor read and includes archived suppliers for historical orders. The order list API accepts `vendor_party_id` with the existing order read grant and filters by the same supplier identity already returned on each order.

Supplier lookup supports `q` (name or vendor code, at most 200 characters), `active` and an exact `party_id` filter. Names on order lists are resolved through at most 25 bounded supplier lookups. `%`, `_`, quotes and backslashes remain literal search text. Unauthorized users do not fetch supplier/company directories. Empty results and failed requests have separate states.

Save uses a synchronous submission guard. Validation retains entered fields. If a create response fails ambiguously, the form preserves its values and disables repeat submission, directing the user to **Check orders** or **Check suppliers**. There is no automatic retry or durable create-idempotency claim. Search helps find a committed document when its response was lost.

## Confirmation, approval, cancellation and print

Draft details show a read-only readiness check (`GET /purchase/orders/{id}/confirmation`). It explains missing items, inactive suppliers, disabled numbering and exact high-value approval requirements. Confirmation uses `POST /purchase/orders/{id}/confirm` with `{}`. The saved order row is locked and its company is authoritative; a mismatched legacy `company_id` override conflicts before allocation. Empty or non-draft orders cannot confirm. Missing `PO` numbering initializes on first successful use; custom and disabled settings remain unchanged. Number, status, audit and event writes commit atomically. Concurrent/repeated confirmation allocates one number; a cancellation race has one winner.

`GET/POST /purchase/orders/{id}/approval` provides an order-scoped adapter to Core approvals. Creation requires the exact order-read/manage and approval-read/request permissions, uses server-derived subject/action/requester, locks the order and reuses pending/approved requests. A rejected/cancelled request allows an explicit new request. Decisions reuse the Core endpoint and retain separation of duties. Confirmation resolves an existing approved request for this tenant/order/action; exact totals govern the threshold, never rounded display values. This is not a general approval inbox, notification sender or configurable workflow engine.

**Cancel draft** offers **Keep draft** or **Cancel order**; confirmed orders are not reversible through this primitive. Source RFQs remain awarded. Both mutations share a submission lock and require reload after failed/ambiguous responses. Confirmation and cancellation do not receive goods or alter Inventory/Accounting.

## Edit draft items

Open a draft and choose **Edit items**. Adjust the lines and review the exact total before saving. The supplier, company and currency stay attached to the order. Editing becomes available again after a rejected approval. A pending or approved request protects the reviewed lines until the order is confirmed or the approval is resolved.

`PATCH /api/v1/purchase/orders/{id}` accepts `expected_version` and the replacement item list. The server locks the order and advances the draft revision with the line changes, audit and event. If a teammate saved first, the form retains the stale input and asks you to reload the saved order. Reload also recovers a lost save response. The browser supplies the reviewed revision when requesting approval and confirming. Older approvals without a revision apply only to revision one. Migration `0022_purchase_draft_versions` starts existing orders at revision one and preserves their receipts.

Acceptance: open the same draft in two tabs, change the first item in both, and save one tab. The other tab should show the stale input and refuse the save. Reload, request approval for the current draft if required, and verify the edit action is unavailable during review. Confirm the reviewed revision and record receipt from the resulting order.

## Receipt status and history

After all items arrive, open the confirmed order and choose **Record receipt**. Add an optional delivery note and confirm. The order keeps its confirmation and number and shows the recorded receipt time and note. The list can filter **Awaiting receipt** and **Received**. Order readers can see receipt history. Recording a receipt requires order manage permission.

`POST /api/v1/purchase/orders/{id}/receive` accepts a JSON object with optional `note`. It locks the confirmed order and records the full receipt once. A retry with the same normalized note returns the saved receipt. A different note conflicts after receipt. The browser can recover a lost response by retrying the same receipt or reloading the order. The recorded receipt creates one audit entry and one `purchase.order.received` event.

Purchase receipt history tracks the full supplier delivery. Receipt notes appear in the browser's history section. The printed purchase order remains the order document.

Migration `0021_purchase_order_receipts` adds nullable receipt fields to the existing order. Previously confirmed orders keep their numbers, lines and approval history and appear as awaiting receipt. Review earlier migrations in sequence and apply this revision before running the updated Purchase workers.

Acceptance: confirm two orders, record the full receipt on one, and drop its first response. Retry the same receipt and reload to verify one saved timestamp and note. Filter by both receipt states. Check that an order reader can view the note and that the Purchase-only app still runs without Inventory or Accounting.

## Add a supplier delivery to stock

While creating or editing a draft, **Add Inventory item** copies an active product's code and stock unit. Enter quantity and price as usual. This picker requires active Inventory and catalog read permission. Manual item entry remains available.

After recording a full delivery, choose **Add to stock**, select an active warehouse in the order's company, and confirm. Inventory uses the saved purchase quantities. Each purchase item needs an active Inventory product with the exact same code and stock unit. Repeated lines for that product combine into one exact quantity. A missing product, different unit, out-of-range total, or invalid warehouse rejects the whole stock receipt.

Use this action only for deliveries that have yet to be entered in Inventory. Standalone receipts are independent records and cannot be matched to earlier purchase deliveries. The order shows the posted Inventory receipt number and a link. If the response is lost, choose **Check stock receipt**. If the linked receipt is reversed, the order shows that status. Any stock correction after reversal uses the standalone Inventory receipt workflow.

The composition layer exposes `GET` and `POST /api/v1/purchase/orders/{id}/stock-receipt` only when both modules are selected. Both require current tenant activation, consent, purchase order read and Inventory receipt read. Posting additionally requires receipt manage, catalog read and warehouse read. The request accepts only `warehouse_id`. It does not modify the Purchase receipt or post an Accounting entry.

The v1 identity is `UUID5(NAMESPACE_URL, "corebase.purchase.stock-receipt.v1:{tenant_id}:{order_id}")`. Keep this identity stable after release. A transaction lock serializes that identity across users. The first successful post returns 201. The same warehouse returns the stored receipt and its current status with 200, including after reversal. A different warehouse conflicts once posted. Numbering, stock, the link's audit entry and Inventory events commit in one transaction. The link is recovered from the durable receipt identity and needs no new schema.

Acceptance: record a Purchase delivery of `2.000001` with a matching Inventory item and verify stock is still empty. Add it to stock, drop the response, then check the receipt and verify one stock movement. Repeat as a different authorized operator and verify the same receipt. Reverse it in Inventory and verify the Purchase link shows the reversal and never applies that handoff a second time.

**Print order** uses the browser print/save-PDF dialog. It includes saved supplier/company, lifecycle dates, full reference, items, currency and exact totals, while hiding navigation, approval details and write controls. A shared lower-level paper layout and decimal-string display are used by Sales and Purchase. There is no server PDF dependency or implied invoice/tax compliance. Zero padding is removed from displayed quantities/prices without rounding.

## Upgrade and coordination

Select `purchase`, apply the migration chain through `0018_purchase_line_positions`, register/install/consent/enable the Purchase manifest, and grant the appropriate existing permissions. Foundation-only or Purchase-disabled deployments expose no usable Purchase operations.

Forward migration 0018 follows the prerequisite Sales head 0017. It adds positive, per-document unique line positions to RFQs and purchase orders. Existing data keeps the previous created-at/ID read order across every tenant; historical entry order cannot be recovered. New standalone and RFQ-awarded orders retain input/source order. Stop old workers while applying 0018, then run matching code: old writers do not populate positions. Published migrations are unchanged; restore/current-head proofs follow 0018.

This local branch is `codex/purchase-orders` in `C:\Projects\CoreBase-Purchase`, with independent environment/database state. It was created from fetched main and fast-forwarded to the local prerequisite Sales checkpoint `8f99847`. Review/merge Sales before the Purchase milestone; rebase the Purchase-only commit on the accepted main and serialize migration review. No remote PR or coordination message has been sent.

Shared edits are limited to the Purchase workspace entry and generic-fetch bypass in `App.tsx`, extraction of decimal helpers to `money.ts` with a compatible Sales facade, migration 0018/current-head expectations, and this owner's mission log. Shared lower-level draft actions, approval controls and print CSS are now reused by Sales and Purchase; each module retains its own service adapter and endpoints. No global design, role bootstrap, dependency manifest or lockfile change is needed.

## Acceptance

Real PostgreSQL coverage in `test_purchase_workspace.py` checks standalone exact persistence/audit, supplier literal search and inactive-party rejection, exact permissions, tenant/company/module isolation, filtered pagination, ordered 200-line direct/RFQ-awarded orders, position constraints and upgrades across tenants. Existing Purchase gates remain relevant to the unchanged lifecycle APIs. Module-local frontend tests exercise exact arithmetic and each creation/read permission boundary.

Manual acceptance:

1. Enable only Purchase. Create a supplier inline, choose a company, enter `0.1 x 0.2` and `0.000001 x 0.000001`; verify `0.020000000001` in the selected currency before and after save/refresh.
2. Check invalid quantities/prices focus the relevant input and preserve the form. Cancel leaves no order; a separately saved supplier remains.
3. Verify supplier/order pagination and literal `%` search, status filtering, clear filters and retry after a load error.
4. Verify readers have no create controls; order-only readers retain details without supplier/company lookups. A creator without vendor-manage cannot register suppliers.
5. Check single, multiple and absent company states, explicit currency and preservation of a currency entered during a slow company load.
6. Simulate committed-but-lost supplier and order responses. Further create is blocked; find the saved record and reopen it without creating another.
7. Use keyboard controls and a 390px viewport. Item tables scroll horizontally without widening the page.

Lifecycle acceptance: confirm a draft using its stored company; verify default/custom/disabled numbering and exact approval thresholds. Request, reject, re-request and approve as another user, then confirm. Check inactive supplier, empty legacy order, cross-tenant and read-only behavior, simultaneous confirmation/cancellation, and committed-but-lost responses. Reload reflects persisted state without another number or event. Print a high-value draft and verify no approval or write controls appear.
