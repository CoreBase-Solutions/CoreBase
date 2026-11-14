"""Inventory module manifest — ADR-0004 §8.3 Manifest v2, tier ``business-module``.

Declared statically so the module lifecycle can register it without any
dynamic loading (INV-20): a first-party module ships its manifest as code.

Phase numbering note: the §30 table row for Inventory + Integration v1
reads "5 — Inventory + Integration platform v1" in v1.0 prose; ADR-0019
inserted the Business Foundation phase before CRM, shifting executed
numbering +1 (Sales became Phase 4, Purchase Phase 5). The Inventory row is
executed as **Phase 6** (ADR-0022 §3); this manifest description cites both
for traceability.
"""

from typing import Any

INVENTORY_MODULE_NAME = "corebase.inventory"
INVENTORY_DISPLAY_NAME = "CoreBase Inventory"
INVENTORY_VERSION = "1.0.0"
INVENTORY_API_VERSION = "^1.0.0"

INVENTORY_PERMISSIONS: tuple[dict[str, str], ...] = (
    {"key": "corebase.inventory.warehouse.read", "resource": "warehouse", "action": "read"},
    {"key": "corebase.inventory.warehouse.manage", "resource": "warehouse", "action": "write"},
    {"key": "corebase.inventory.catalog.read", "resource": "product", "action": "read"},
    {"key": "corebase.inventory.catalog.manage", "resource": "product", "action": "write"},
    {"key": "corebase.inventory.receipt.read", "resource": "receipt", "action": "read"},
    {"key": "corebase.inventory.receipt.manage", "resource": "receipt", "action": "write"},
    {"key": "corebase.inventory.shipment.read", "resource": "shipment", "action": "read"},
    {"key": "corebase.inventory.shipment.manage", "resource": "shipment", "action": "write"},
    {"key": "corebase.inventory.reorder.manage", "resource": "reorder_policy", "action": "write"},
)

INVENTORY_EVENTS: tuple[str, ...] = (
    "inventory.receipt.received",
    "inventory.receipt.cancelled",
    "inventory.shipment.shipped",
    "inventory.shipment.cancelled",
    "inventory.transfer.completed",
    "inventory.stock.low",
    "inventory.stock.counted",
)

INVENTORY_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": INVENTORY_MODULE_NAME,
    "version": INVENTORY_VERSION,
    "api_version": INVENTORY_API_VERSION,
    "tier": "business-module",
    "display_name": INVENTORY_DISPLAY_NAME,
    "description": (
        "Warehouses (branch-scoped), products on the Business Foundation unit "
        "registry, goods receipts and shipments against an append-only stock "
        "ledger with tenant-declared reorder threshold events. §30 Inventory "
        "+ Integration platform v1 row (Phase 6 after ADR-0019's foundation "
        "insertion; ADR-0022)."
    ),
    "provides": {"module": "inventory"},
    "requires": {},
    "conflicts": [],
    "permissions": [dict(p) for p in INVENTORY_PERMISSIONS],
    "contributes": {
        "events": {"emits": list(INVENTORY_EVENTS), "subscribes": []},
        "ui": {
            "workspaces": ["inventory.main"],
            "navigation": [
                "inventory.warehouses",
                "inventory.products",
                "inventory.receipts",
                "inventory.shipments",
                "inventory.transfers",
                "inventory.stock_counts",
            ],
        },
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}

__all__ = [
    "INVENTORY_API_VERSION",
    "INVENTORY_DISPLAY_NAME",
    "INVENTORY_EVENTS",
    "INVENTORY_MANIFEST",
    "INVENTORY_MODULE_NAME",
    "INVENTORY_PERMISSIONS",
    "INVENTORY_VERSION",
]
