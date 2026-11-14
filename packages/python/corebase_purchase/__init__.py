"""CoreBase Purchase — Phase 5 (§30 "4 — Purchase" row, post-ADR-0019 numbering).

Third standard business module (CRM was Phase 3, Sales was Phase 4). It
CONSUMES the Business Foundation (Party identity, vendor role vocabulary as
DATA, NumberSeries) and the Phase 1 platform (module lifecycle,
PolicyService choke point, AuditService, approvals primitive, transactional
outbox). The Platform Core does not know Purchase exists: the composition
root mounts the Purchase router explicitly (INV-01 direction —
machine-enforced by ``boundary_check``). Sibling-module joins go through
Foundation identity (Party) and events — never another module's internal
tables (§7, machine-enforced).

Scope (§30 Phase 4 row "4 — Purchase", executed as Phase 5 per ADR-0022):
- vendors as Party-role projections: a vendor is an organization Party
  holding the ``vendor`` role (DATA vocabulary, ADR-0021 §3) anchored by
  THIS module's deactivate-only ``purchase_vendors`` row — no Foundation
  schema fork, no module-local party model;
- RFQs with exact-priced lines, awardable one-way into a purchase order;
- purchase orders created standalone OR awarded from an RFQ, confirmed
  with the Foundation NumberSeries (doc type ``PO``) per acting company,
  cancellable while open;
- approvals via the Phase 1 primitive: purchase orders above the approval
  threshold require an APPROVED approval request (requester ≠ decider SoD,
  PolicyService-checked) before confirmation — the §30 exit criterion
  ("PO approval audited end-to-end");
- full supplier receipt is recorded on a confirmed order. The separate
  ``purchase.order.goods-receipt-handoff`` contract remains available to
  optional connectors. Inventory owns the stock ledger (ADR-0022).

Purchase prices are ERP business-domain monetary data (INV-09 exact
decimals) — NOT platform monetization (ADR-0018 §5 defers how CoreBase
itself is sold; §10 forbids commercial entitlement engines here).

Installed != enabled != authorized: Purchase routes authorize through
PolicyService like every other surface; module state never widens runtime
permissions (§32, INV-13). Purchase events are declared in the manifest and
published through the ONE transactional outbox (ADR-0005).
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .api import PURCHASE_PREFIX, router_purchase
from .manifest import (
    PURCHASE_EVENTS,
    PURCHASE_MANIFEST,
    PURCHASE_MODULE_NAME,
    PURCHASE_PERMISSIONS,
    PURCHASE_VERSION,
)
from .orders import (
    APPROVAL_THRESHOLD,
    APPROVAL_THRESHOLD_MINOR,
    OrderError,
    OrderNotFoundError,
    OrderStateError,
    PurchaseOrderService,
    po_total_exact,
    po_total_minor,
)
from .pricing import validate_purchase_input
from .rfqs import (
    PurchaseRFQService,
    RFQError,
    RFQNotFoundError,
    RFQStateError,
)
from .vendors import VendorError, VendorService

__version__ = "0.1.0"

__all__ = [
    "APPROVAL_THRESHOLD",
    "APPROVAL_THRESHOLD_MINOR",
    "PURCHASE_EVENTS",
    "PURCHASE_MANIFEST",
    "PURCHASE_MODULE_NAME",
    "PURCHASE_PERMISSIONS",
    "PURCHASE_PREFIX",
    "PURCHASE_VERSION",
    "OrderError",
    "OrderNotFoundError",
    "OrderStateError",
    "PurchaseOrderService",
    "PurchaseRFQService",
    "RFQError",
    "RFQNotFoundError",
    "RFQStateError",
    "VendorError",
    "VendorService",
    "po_total_exact",
    "po_total_minor",
    "router_purchase",
    "validate_purchase_input",
]


def __getattr__(name: str) -> Any:
    """Load HTTP adapters only when explicitly requested by a deployment."""
    if name in ("PURCHASE_PREFIX", "router_purchase"):
        from . import api

        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
