"""Purchase module manifest — ADR-0004 §8.3 Manifest v2, tier ``business-module``.

Declared statically so the module lifecycle can register it without any
dynamic loading (INV-20): a first-party module ships its manifest as code.

Phase numbering note: the §30 table row for Purchase reads "4 — Purchase" in
v1.0 prose; ADR-0019 inserted the Business Foundation phase before CRM,
shifting executed numbering +1 (Sales became Phase 4). Purchase is executed
as Phase 5 (ADR-0022 §3); the module description cites both for
traceability.
"""

from typing import Any

PURCHASE_MODULE_NAME = "corebase.purchase"
PURCHASE_DISPLAY_NAME = "CoreBase Purchase"
PURCHASE_VERSION = "1.0.0"
PURCHASE_API_VERSION = "^1.0.0"

PURCHASE_PERMISSIONS: tuple[dict[str, str], ...] = (
    {"key": "corebase.purchase.vendor.read", "resource": "vendor", "action": "read"},
    {"key": "corebase.purchase.vendor.manage", "resource": "vendor", "action": "write"},
    {"key": "corebase.purchase.rfq.read", "resource": "rfq", "action": "read"},
    {"key": "corebase.purchase.rfq.manage", "resource": "rfq", "action": "write"},
    {"key": "corebase.purchase.order.read", "resource": "purchase_order", "action": "read"},
    {"key": "corebase.purchase.order.manage", "resource": "purchase_order", "action": "write"},
)

PURCHASE_EVENTS: tuple[str, ...] = (
    "purchase.vendor.registered",
    "purchase.rfq.created",
    "purchase.rfq.sent",
    "purchase.rfq.awarded",
    "purchase.order.created",
    "purchase.order.confirmed",
    "purchase.order.cancelled",
    "purchase.order.goods-receipt-handoff",
    "purchase.order.received",
    "purchase.order.edited",
)

PURCHASE_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": PURCHASE_MODULE_NAME,
    "version": PURCHASE_VERSION,
    "api_version": PURCHASE_API_VERSION,
    "tier": "business-module",
    "display_name": PURCHASE_DISPLAY_NAME,
    "description": (
        "Vendors as Party-role projections, RFQs, and purchase orders with "
        "approvals via the Phase 1 primitive, on top of the Business "
        "Foundation. §30 Purchase row (Phase 5 after ADR-0019's foundation "
        "insertion; ADR-0022)."
    ),
    "provides": {"module": "purchase"},
    "requires": {},
    "conflicts": [],
    "permissions": [dict(p) for p in PURCHASE_PERMISSIONS],
    "contributes": {
        "events": {"emits": list(PURCHASE_EVENTS), "subscribes": []},
        "ui": {
            "workspaces": ["purchase.main"],
            "navigation": ["purchase.vendors", "purchase.rfqs", "purchase.orders"],
        },
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}

__all__ = [
    "PURCHASE_API_VERSION",
    "PURCHASE_DISPLAY_NAME",
    "PURCHASE_EVENTS",
    "PURCHASE_MANIFEST",
    "PURCHASE_MODULE_NAME",
    "PURCHASE_PERMISSIONS",
    "PURCHASE_VERSION",
]
