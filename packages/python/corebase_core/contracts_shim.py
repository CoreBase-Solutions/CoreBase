"""Internal alias module.

``corebase_core`` consumes the Phase 0 contract package (``corebase_contracts``)
directly; this shim exists only to keep import lines short inside the core.
It adds zero behavior and re-exports the public contract surface.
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
