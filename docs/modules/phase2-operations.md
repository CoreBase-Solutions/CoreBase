# Phase 2 Spec — Operations Loop (Inventory + Purchase + Stock Connectors)

> **Goal:** Support product-based SMEs (trading, retail, warehousing, distribution) with an append-only Stock Ledger, Purchase Orders & Vendor Bills, and optional idempotent connectors between Purchase, Inventory, and Sales.

## 1. Must-Have Day-1 User Flows

### Inventory (`modules/inventory/`)
- Manage **Products** (`sku`, `name`, `unit`, active status) and **Warehouses** (scoped to a legal company).
- Append-only **Stock Ledger** (`UPDATE`/`DELETE` revoked from app role) paired with row-locked `(warehouse_id, product_id)` stock balances:
  - **Receive Stock** (`RCV-00001`, idempotent, positive quantity)
  - **Ship Stock** (`SHP-00001`, idempotent, row-locked shortage guard prevents negative stock)
  - **Inter-Warehouse Transfer** (`TRF-00001`, same company, deterministic lock ordering, 2 atomic ledger entries)
  - **Reverse Movement** (`REV-00001`, compensating ledger entries — never edits history)
  - **Physical Stock Count** (`CNT-00001`, checks movement counter under lock, posts signed adjustment delta)
  - **Reorder Points** (minimum threshold per warehouse + product, low-stock indicator)
- Query **Stock by Warehouse**, **Stock by Product**, and **Movement History** (filtered before pagination).

### Purchase (`modules/purchase/`)
- Create, edit (optimistic `version`), confirm (`PO-00001`), receive (delivery note), and cancel **Purchase Orders** for shared `core.Party` vendors with exact `NUMERIC(20,6)` line math.
- Create **Vendor Bills** (standalone or idempotently from a confirmed/received PO), post (`BILL-00001`, immutable), and record append-only **Supplier Payments** (overpayment guard, auto `partially_paid` → `paid`, open payables summary by currency).

### Optional Connectors (`connectors/stock_handoff.py`)
- `POST /api/v1/purchase/orders/{order_id}/receive-to-inventory` — mounted only when BOTH `purchase` and `inventory` are deployed; matches active products by exact `sku` and `unit`, aggregates repeated lines, and creates an idempotent receipt (`po-rcv:<order_id>`).
- `POST /api/v1/sales/orders/{order_id}/ship-from-inventory` — mounted only when BOTH `sales` and `inventory` are deployed; validates stock across all matched lines and creates an idempotent shipment (`so-shp:<order_id>`).

## 2. Explicitly Out of Scope (Phase 2)
- No batch/lot/serial-number tracking or FIFO/LIFO costing layers (Phase 3+ if needed).
- No automated accounting journal posting (Phase 3).
- No barcode hardware drivers or multi-step warehouse pick/pack/wave routing.

## 3. Module Isolation & Invariants
- Zero cross-module imports or cross-module database foreign keys between `inventory`, `purchase`, and `sales`.
- Forced PostgreSQL RLS on all 11 tables; `inventory_ledger_entries` and `purchase_payments` are append-only at the database privilege level.
