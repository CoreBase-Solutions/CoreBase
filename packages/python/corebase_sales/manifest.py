"""Sales module manifest — ADR-0004 §8.3 Manifest v2, tier ``business-module``.

Declared statically so the module lifecycle can register it without any
dynamic loading (INV-20): a first-party module ships its manifest as code.

Phase numbering note: the §30 table row for Sales reads "3 — Sales" in
v1.0 prose; ADR-0019 inserted the Business Foundation phase before CRM,
shifting executed numbering +1. Sales is executed as Phase 4 (ADR-0022);
the module description cites both for traceability.
"""

from typing import Any

SALES_MODULE_NAME = "corebase.sales"
SALES_DISPLAY_NAME = "CoreBase Sales"
SALES_VERSION = "1.0.0"
SALES_API_VERSION = "^1.0.0"

SALES_PERMISSIONS: tuple[dict[str, str], ...] = (
    {"key": "corebase.sales.quote.read", "resource": "quote", "action": "read"},
    {"key": "corebase.sales.quote.manage", "resource": "quote", "action": "write"},
    {"key": "corebase.sales.order.read", "resource": "order", "action": "read"},
    {"key": "corebase.sales.order.manage", "resource": "order", "action": "write"},
    {"key": "corebase.sales.pricing.read", "resource": "pricebook", "action": "read"},
    {"key": "corebase.sales.pricing.manage", "resource": "pricebook", "action": "write"},
)

SALES_EVENTS: tuple[str, ...] = (
    "sales.quote.created",
    "sales.quote.updated",
    "sales.quote.converted",
    "sales.order.created",
    "sales.order.edited",
    "sales.order.confirmed",
    "sales.order.delivered",
    "sales.order.inventory-handoff",
    "sales.order.cancelled",
    "sales.price.updated",
    "sales.price.archived",
)

SALES_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": SALES_MODULE_NAME,
    "version": SALES_VERSION,
    "api_version": SALES_API_VERSION,
    "tier": "business-module",
    "display_name": SALES_DISPLAY_NAME,
    "description": (
        "Quotes, orders, delivery-handoff contract events, and exact-decimal "
        "sales pricing on top of the Business Foundation. §30 Sales row "
        "(Phase 4 after ADR-0019's foundation insertion; ADR-0022)."
    ),
    "provides": {"module": "sales"},
    "requires": {},
    "conflicts": [],
    "permissions": [dict(p) for p in SALES_PERMISSIONS],
    "contributes": {
        "events": {"emits": list(SALES_EVENTS), "subscribes": []},
        "ui": {"workspaces": ["sales.main"], "navigation": ["sales.quotes", "sales.orders"]},
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}

__all__ = [
    "SALES_API_VERSION",
    "SALES_DISPLAY_NAME",
    "SALES_EVENTS",
    "SALES_MANIFEST",
    "SALES_MODULE_NAME",
    "SALES_PERMISSIONS",
    "SALES_VERSION",
]
