"""@corebase/contracts Python port — shared value objects and primitives.

Responsibilities migrated (ARCHITECTURE.md §7.2, §13.2, §17.2):
- Actor model (user | service | ai | system) — subject of every policy check and audit event.
- TenantContext — carried end-to-end (INV-14); missing context fails closed (§12.1).
- Money — integer minor units only, never floating-point (INV-09).
- Event envelope — ADR-0005 §17.2 shape with at-least-once/idempotency semantics (INV-19).

Wire-format note: ARCHITECTURE.md §17.2 defines envelope fields in snake_case
(`tenant_id`, `occurred_at`); this port follows the architecture, not the older
TypeScript camelCase rendering.
"""

from .actor import Actor, ActorType, TenantContext, require_tenant_id
from .email import PasswordRecoveryDelivery
from .events import (
    DeliverySemantics,
    EventEnvelope,
    EventName,
    make_envelope,
)
from .money import (
    CurrencyCode,
    Money,
    MoneyError,
    RoundingMode,
    add_money,
    compare_money,
    money_from_string,
    parse_money,
    quantize_minor,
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
    "PasswordRecoveryDelivery",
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
