"""CoreBase Business Foundation — Phase 2 (ADR-0019, ADR-0020, ADR-0021).

Industry-neutral, country-neutral business primitives sitting BETWEEN the
Platform Core and future standard business modules:

- Party identity (person | organization) with roles, identifiers, and
  relationships — identity, never business role (ADR-0021);
- reachability: contact points and neutral addresses (country behavior stays
  behind the ADR-0013 provider ports);
- per-company number series with concurrency-safe, transaction-local
  allocation (no REST "next number" resource);
- the Money persistence mapping for the EXISTING ``Money`` value object
  (NUMERIC(20,6) + ISO currency — INV-09; the VO itself is untouched);
- an explicit-conversion Unit of Measure registry (exact decimals, no floats);
- the composite tenant-scoped foreign-key convention (ADR-0020).

Dependency direction (machine-enforced in ``boundary_check``): this package
may import ``corebase_core`` / ``corebase_contracts`` top-level surfaces only;
Platform Core NEVER imports this package (INV-01, ADR-0019). Industry
vocabulary and country fiscal logic are prohibited here by the boundary
scanner.
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .api import PARTIES_PREFIX, UNITS_PREFIX, foundation_routers, router_parties, router_units
from .models import (
    ContactPoint,
    NumberSeries,
    Party,
    PartyAddress,
    PartyIdentifier,
    PartyRelationship,
    PartyRole,
    UnitConversion,
    UnitOfMeasure,
)
from .money_persistence import (
    MONEY_SCALE,
    MoneyPersistenceError,
    amount_to_money,
    money_to_amount,
)
from .numbering import NumberingService, NumberSeriesError, render_series_number
from .parties import PartyError, PartyService
from .units import UnitError, UnitService

__version__ = "0.1.0"

__all__ = [
    "MONEY_SCALE",
    "PARTIES_PREFIX",
    "UNITS_PREFIX",
    "ContactPoint",
    "MoneyPersistenceError",
    "NumberSeries",
    "NumberSeriesError",
    "NumberingService",
    "Party",
    "PartyAddress",
    "PartyError",
    "PartyIdentifier",
    "PartyRelationship",
    "PartyRole",
    "PartyService",
    "UnitConversion",
    "UnitError",
    "UnitOfMeasure",
    "UnitService",
    "amount_to_money",
    "foundation_routers",
    "money_to_amount",
    "render_series_number",
    "router_parties",
    "router_units",
]


def __getattr__(name: str) -> Any:
    """Load HTTP adapters only when explicitly requested by a deployment."""
    if name in (
        "PARTIES_PREFIX",
        "UNITS_PREFIX",
        "foundation_routers",
        "router_parties",
        "router_units",
    ):
        from . import api

        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
