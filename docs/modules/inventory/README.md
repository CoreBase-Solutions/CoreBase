# Inventory

The first browser workflow is deliberately small: products, warehouses, available stock, receipts, shipments and reversals. Inventory runs independently of Sales, Purchase and Accounting. A receipt or shipment changes physical stock immediately; it is not a draft order.

## Setup and daily use

1. Select and enable Inventory, grant tenant consent, and assign the exact permissions required by each operator.
2. Set up a company. In Warehouses, choose that company and one of its branches, or explicitly create a branch if your role permits organization setup. Enter a warehouse code and name.
3. In Products, enter a code, name and existing stock unit code. A unit manager can explicitly register a unit and dimension first. Registration saves the unit separately. Quantities always use the product's registered stock unit; this screen does not infer conversions.
4. Create a receipt, choose an active warehouse and products, enter positive quantities, review and confirm. The receipt adds stock immediately.
5. Check Stock, then create a shipment in the same way. A shipment requires enough available stock for every line. Quantities use exact decimal strings with at most 14 whole and 6 fractional digits. Each product occurs once per document.
6. Open a movement to see its stored reference, status and lines. Reverse it only when correcting the physical record. Shipment reversal returns stock; receipt reversal removes stock and requires sufficient remaining stock. Original movements and reversal entries remain in the append-only ledger.

Lists, pickers, stock and branch lookups are bounded and paginated. Product and warehouse search treats wildcard characters literally. Archived products and warehouses are excluded from new-movement choices. Catalog lists retain their historical visibility. Product names and warehouse details are fetched only with the corresponding read permission.

Select a product in **Stock** to see its warehouse activity, newest first. Use **Movement type** to narrow the list to receipts, shipments, transfers or stock count adjustments. Receipt and shipment filters include reversals. Each row shows the exact signed quantity and movement type. Open the source document if your role can read it. Warehouse readers can view and filter activity without catalog access, with product names restricted.

Use **From date** and **To date** to narrow activity to local calendar days. Either date can be left blank, and the end date includes the entire day. **Clear dates** keeps the selected movement type.

The ledger endpoint accepts optional `product_id`, `newest_first`, `movement_type`, `created_from` and `created_before` parameters. The timestamp bounds are timezone-aware, with an inclusive start and an exclusive end. Filters apply before pagination.

In **Stock**, select a warehouse and use **Search stock by product** to find an item by name or code. The search matches literal text regardless of case and filters the warehouse's balances before pagination. The Stock screen loads labels and stock units with the balance page. [Odoo Locations report](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/inventory/warehouses_storage/reporting/locations.html)

Choose **By product** in **Stock** to see the on-hand quantity and unit for each warehouse where the product has movement history. Select a warehouse in the results to open that product's activity there. Zero balances and inactive warehouses stay visible for tracing past movements. The product picker includes archived items. This view requires both catalog and warehouse read access.

From **Products**, use **View stock** to open the same report for that product. The selected product has a shareable URL and stays selected on refresh.

The stock-level API accepts optional `q` and `include_product=true` parameters for catalog readers. Warehouse-only readers retain access to the original balance response. No migration is needed.

## Numbering and company authority

The stored warehouse company determines receipt and shipment company/numbering. The legacy optional `company_id` request field must match it. Warehouse setup rejects a branch from a different company. These checks occur before number allocation. Existing historical warehouse records are not silently rewritten.

A missing `GRN` or `SHIP` series initializes on first successful use with the matching prefix. Custom series retain their settings; disabled series remain disabled. Stock, numbering, audit and events commit together. A failed shipment does not consume a number. Historical migration files are unchanged; this increment needs no new migration.

## Retry contract

Receipt and shipment creation accept an optional UUID `Idempotency-Key` header. New documents return 201; an identical replay by the same actor returns the original document with 200. A changed warehouse, company hint, owner or product/quantity set conflicts. Exact equivalent quantities and reordered unique product lines describe the same movement.

Keys are isolated by tenant, actor and movement kind. The permanent identity is UUID5 under `NAMESPACE_URL` of canonical compact JSON containing `corebase.inventory.create.v1`, kind, tenant ID, actor ID and key. This namespace/version must not change after release. A transaction advisory lock serializes same-key requests. Persisted document identity provides durable replay without a cache, expiry or extra table. A failed transaction leaves the key retryable. A canceled or archived original is returned on replay without applying stock again. Authorization still runs on every request.

The browser keeps one key and frozen request while an outcome is unknown. Retry the same movement from that form; do not start a new physical movement to recover an uncertain response. An explicit rejection allows correction. Reversal endpoints retain their existing guarded state transitions; after an uncertain reversal the browser reloads the saved status.

## Permissions and shared changes

Warehouse, catalog, receipt and shipment read/manage permissions remain separate. Creating a movement in the browser also requires catalog and warehouse read access for named selection. Warehouse setup requires tenancy read; creating companies/branches requires tenancy manage. Registering units requires Foundation units manage. Workspace discovery exposes that permission only when already granted; it does not grant it or activate Inventory.

Shared review scope: minimal App routing, a shared company-picker extracted from Purchase with its existing facade retained, exact company/branch filters on the Core branch list, and policy-filtered unit-management visibility. No sibling business-module imports, dependency changes or schema changes. Review Sales and Purchase prerequisites first; rebase the Inventory-only milestone onto accepted main before publication. This branch is local and implies no remote issue, review, CI or deployment.

## Warehouse transfers

Open **Transfers** to move available stock between two active warehouses in the same company. Select the source first. The destination picker uses the same company and excludes the source. Enter each product and quantity once, add an optional note, then review and confirm. Both warehouses update in one transaction. An unavailable item rejects the entire transfer. The reference, quantities and note stay in transfer history. A correction is a separate transfer in the opposite direction, subject to available stock.

Transfer history requires both receipt and shipment read. Creating a transfer requires both manage permissions. The browser also needs warehouse and product read for named selection. The API requires a UUID `Idempotency-Key`. A replay returns the same document, and a changed request with that key conflicts. Transfers record an audit entry and emit `inventory.transfer.completed` with the transfer reference and both warehouse IDs.

Migration `0019_inventory_transfers` adds immutable transfer headers and links two signed ledger entries per product. Existing ledger rows retain their quantities and links. Run the migration before starting the updated workers and restart the Inventory workers together so they use the same stock lock order.

Transfer acceptance: receive `10.000001` into a source warehouse and move `3.000001` to a second warehouse. Verify balances of `7` and `3.000001`. Attempt a larger transfer and verify both balances are unchanged. Retry after losing the response to a successful transfer and verify the original reference and one pair of ledger movements.

## Physical stock counts

Open **Counts** and choose an active warehouse and product. The form shows the ledger balance and the product's stock unit. Enter the observed quantity, including zero for an empty shelf, and a reason. Review the old and counted quantities before confirming. The recorded count remains in history. A discrepancy appends one signed stock adjustment. A matching count records the observation without appending a movement.

The stock response includes a movement counter for the selected product and warehouse. The count request carries that counter. If stock moved since the balance was loaded, the server rejects the request and the form asks you to reload and review. This catches two intervening movements whose quantities cancel each other out. A UUID `Idempotency-Key` allows the same request to reopen its original count. A different count with the same key conflicts.

Counts require both receipt and shipment read to view and both manage grants to record. The browser uses warehouse and product read for selection. History stores the previous balance, observed quantity, reason and adjustment. Audit and `inventory.stock.counted` events are committed with the count. Migration `0020_inventory_stock_counts` adds the count history and a nullable ledger reference while preserving prior ledger movements.

Count acceptance: load a balance of `5.000001`, then receive and ship `1` before confirming a count of `3`. The stale request must fail even though the balance still reads `5.000001`. Reload the balance, review and confirm. Verify one adjustment of `-2.000001`, available stock `3`, and the same saved count after retrying a lost response. An observed quantity that matches the ledger should create a count record with a zero adjustment.

## Reorder points

Open **Reorder points** and choose a warehouse and product. Save a threshold in the product's stock unit, or remove it after confirming. The threshold accepts exact decimal values with up to 14 whole and 6 fractional digits, including zero and negative values. Inactive products and warehouses are marked in the pickers so existing thresholds can still be removed. Setting a threshold requires an active pair.

This screen requires `corebase.inventory.reorder.manage` plus warehouse and catalog read access for named selection. The pair lookup returns the saved threshold or `null` and requires the same manage grant as writes. Changes are audited. After an uncertain response, reload the pair before trying again.

Stock movements evaluate the threshold. Inventory emits `inventory.stock.low` once when the balance is at or below it, and re-arms the alert after a movement brings the balance above it. Saving a threshold alone does not move stock or create a purchase order.

## Current limits and acceptance

When Purchase is enabled, a recorded supplier delivery can be explicitly added to stock from its purchase order. When Sales is enabled, a confirmed order can be explicitly shipped from stock. The resulting documents appear in Inventory history and can be reversed there. See the [Purchase receipt guide](../purchase/README.md#add-a-supplier-delivery-to-stock) and [Sales shipment guide](../sales/README.md#ship-from-stock) for matching, retries and permissions. Inventory also supports standalone receipts and shipments. No cost valuation, reservations, lots, serial tracking or tax/accounting compliance is claimed by these screens.

Manual acceptance: start an Inventory-only application, register unit `each`, create a product and warehouse, receive `10.000001`, ship `3.000001`, and verify available stock `7`. Reverse the shipment and verify `10.000001`. Drop a successful receipt response and retry from its frozen form: one receipt and one ledger movement must remain. Verify a movement-only reader makes no catalog/warehouse requests, and that a warehouse-only reader can view stock without product metadata. Run the real PostgreSQL gates, build, types and lint before review.
