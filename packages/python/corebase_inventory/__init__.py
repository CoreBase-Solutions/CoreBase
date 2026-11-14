"""CoreBase Inventory — Phase 6 (§30 "5 — Inventory + Integration platform
v1" row, post-ADR-0019 numbering per ADR-0022).

Fourth standard business module (CRM was Phase 3, Sales Phase 4, Purchase
Phase 5). It CONSUMES the Business Foundation (unit registry for the
products' stock-keeping units, NumberSeries for GRN/SHIP document numbers)
and the Phase 1 platform (module lifecycle, PolicyService choke point,
AuditService, transactional outbox). The Platform Core does not know
Inventory exists: the composition root mounts the Inventory router
explicitly (INV-01 direction — machine-enforced by ``boundary_check``).
Sibling-module joins go through Foundation identity and events — never
another module's internal tables (§7, machine-enforced).

Scope (§30 row 5, executed as Phase 6):
- warehouses scoped to a Phase 1 branch per acting fiscal company;
- tenant products whose stock-keeping unit resolves through the Foundation
  unit registry (products/UoM — no second unit system);
- goods receipts and shipments with exact-decimal quantities (INV-09
  discipline applied to quantities);
- an APPEND-ONLY stock ledger (INV-18): the runtime role holds INSERT/SELECT
  only; corrections are new reversing entries; balances are pure SUMs;
  idempotency is enforced at the storage layer (partial UNIQUE per
  (producing act, product movement) — one ledger entry per product line of
  a multi-product document, INV-19);
- tenant-declared reorder thresholds with exactly-once ``inventory.stock.low``
  fact events per level crossing (§30 "threshold events"), evaluated
  atomically with the ledger commit (ADR-0005).

Goods receipt is the CONSUMING side of the Purchase ``purchase.order.
goods-receipt-handoff`` declared vocabulary (Phase 5, never emitted there):
Phase 6 receipts are created through THIS module's authorized API; the
handoff stays the event-driven integration seam for later phases. No
Purchase table is read or written here.

Installed != enabled != authorized: Inventory routes authorize through
PolicyService like every other surface; module state never widens runtime
permissions (§32, INV-13). Inventory events are declared in the manifest and
published through the ONE transactional outbox (ADR-0005).
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .api import INVENTORY_PREFIX, router_inventory
from .catalog import InventoryCatalogService
from .errors import (
    CatalogError,
    DocumentNotFoundError,
    DocumentStateError,
    InventoryError,
    ProductNotFoundError,
    StockError,
    StockLedgerError,
    WarehouseNotFoundError,
)
from .manifest import (
    INVENTORY_EVENTS,
    INVENTORY_MANIFEST,
    INVENTORY_MODULE_NAME,
    INVENTORY_PERMISSIONS,
    INVENTORY_VERSION,
)
from .quantities import QuantityError
from .stock import StockService

__version__ = "0.1.0"

__all__ = [
    "INVENTORY_EVENTS",
    "INVENTORY_MANIFEST",
    "INVENTORY_MODULE_NAME",
    "INVENTORY_PERMISSIONS",
    "INVENTORY_PREFIX",
    "INVENTORY_VERSION",
    "CatalogError",
    "DocumentNotFoundError",
    "DocumentStateError",
    "InventoryCatalogService",
    "InventoryError",
    "ProductNotFoundError",
    "QuantityError",
    "StockError",
    "StockLedgerError",
    "StockService",
    "WarehouseNotFoundError",
    "router_inventory",
]


def __getattr__(name: str) -> Any:
    """Load HTTP adapters only when explicitly requested by a deployment."""
    if name in ("INVENTORY_PREFIX", "router_inventory"):
        from . import api

        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
