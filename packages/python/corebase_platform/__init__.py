"""Platform Core public seam — ADR-0004, ARCHITECTURE.md §6.2.

"Modules import only the platform seam (`corebase_platform`, the successor of
the historical `@corebase/platform`) and other modules' public-api."
Phase 0: this package is the single sanctioned import surface for future
business modules / packs. It re-exports contract-level names only; it adds
no behavior and must stay small (§6.4 God-Core prevention).
"""

from corebase_contracts import (
    Actor,
    ActorType,
    CurrencyCode,
    DeliverySemantics,
    EventEnvelope,
    EventName,
    Money,
    MoneyError,
    RoundingMode,
    TenantContext,
    add_money,
    compare_money,
    make_envelope,
    money_from_string,
    parse_money,
    quantize_minor,
    require_tenant_id,
    subtract_money,
)

__all__ = [
    "Actor",
    "ActorType",
    "CurrencyCode",
    "DeliverySemantics",
    "EventEnvelope",
    "EventName",
    "Money",
    "MoneyError",
    "RoundingMode",
    "TenantContext",
    "add_money",
    "compare_money",
    "make_envelope",
    "money_from_string",
    "parse_money",
    "quantize_minor",
    "require_tenant_id",
    "subtract_money",
]
