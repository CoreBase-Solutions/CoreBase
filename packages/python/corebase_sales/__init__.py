"""CoreBase Sales — Phase 4 (§30 "3 — Sales" row, post-ADR-0019 numbering).

Second standard business module (first was CRM, Phase 3). It CONSUMES the
Business Foundation (Party identity, NumberSeries) and the Phase 1 platform
(module lifecycle, PolicyService choke point, AuditService, approvals
primitive, transactional outbox). The Platform Core does not know Sales
exists: the composition root mounts the Sales router explicitly (INV-01
direction — machine-enforced by ``boundary_check``). Sibling-module joins
go through Foundation identity (Party) and events — never another module's
internal tables (§7, machine-enforced).

Scope (§30 Phase 4 row, adapted by ADR-0019's resequencing; directive §7):
- quotes with exact-priced lines (INV-09 NUMERIC(20,6) + ISO currency),
  convertible one-way into orders;
- orders confirmed from quotes OR standalone, numbered per company via the
  Foundation NumberSeries, closeable by delivery handoff;
- delivery handoff as a CONTRACT EVENT (``sales.order.inventory-handoff``):
  §30's "order→inventory contract exercised" without implementing inventory
  (Phase 5 owns stock);
- pricing as an ERP sales capability: per-(party, product) ACTIVE price-book
  rows resolved to exact unit prices — NOT platform monetization (ADR-0018
  §5 defers how CoreBase itself is sold; ERP price data is business data);
- approval hooks: large orders can require the Phase 1 approvals primitive
  (requester ≠ decider SoD, PolicyService-checked) before confirmation.

Installed != enabled != authorized: Sales routes authorize through
PolicyService like every other surface; module state never widens runtime
permissions (§32, INV-13). Sales events are declared in the manifest and
published through the ONE transactional outbox (ADR-0005).
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .api import SALES_PREFIX, router_sales
from .manifest import (
    SALES_EVENTS,
    SALES_MANIFEST,
    SALES_MODULE_NAME,
    SALES_PERMISSIONS,
    SALES_VERSION,
)
from .orders import (
    APPROVAL_THRESHOLD,
    APPROVAL_THRESHOLD_MINOR,
    OrderError,
    OrderNotFoundError,
    OrderStateError,
    SalesOrderService,
    order_total_exact,
    order_total_minor,
)
from .pricing import (
    PRICING_MANAGE,
    PRICING_READ,
    PriceBookError,
    PriceBookService,
    resolve_unit_price,
)
from .quotes import QuoteError, QuoteNotFoundError, QuoteStateError, SalesQuoteService

__version__ = "0.1.0"

__all__ = [
    "APPROVAL_THRESHOLD",
    "APPROVAL_THRESHOLD_MINOR",
    "PRICING_MANAGE",
    "PRICING_READ",
    "SALES_EVENTS",
    "SALES_MANIFEST",
    "SALES_MODULE_NAME",
    "SALES_PERMISSIONS",
    "SALES_PREFIX",
    "SALES_VERSION",
    "OrderError",
    "OrderNotFoundError",
    "OrderStateError",
    "PriceBookError",
    "PriceBookService",
    "QuoteError",
    "QuoteNotFoundError",
    "QuoteStateError",
    "SalesOrderService",
    "SalesQuoteService",
    "order_total_exact",
    "order_total_minor",
    "resolve_unit_price",
    "router_sales",
]


def __getattr__(name: str) -> Any:
    """Load HTTP adapters only when explicitly requested by a deployment."""
    if name in ("SALES_PREFIX", "router_sales"):
        from . import api

        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
