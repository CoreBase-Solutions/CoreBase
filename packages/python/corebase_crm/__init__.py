"""CoreBase CRM — Phase 3 (§30 "2 — CRM", first business module; ADR-0019 §5).

The first standard business module. It CONSUMES the Phase 2 Business
Foundation (Party identity, NumberSeries) and the Phase 1 platform
(module lifecycle, authorization choke point, audit, transactional outbox).
The Platform Core does not know CRM exists: the composition root mounts the
CRM router explicitly (INV-01 direction — machine-enforced by
``boundary_check``).

Scope (§30 Phase 3 row, adapted by ADR-0019's resequencing):
- contacts (organization contact people, anchored to Foundation Parties);
- leads with the qualification act that creates a Party + Contact;
- deals: pipeline stages, expected value (exact Money — display data only,
  NO pricing/billing), close as won/lost;
- activities: the polymorphic-subject pattern ADR-0020 §5 explicitly allows
  for legitimate generic infrastructure, bounded to THIS module's subjects
  by a CHECK constraint and dual composite FKs (no open polymorphism).

CRM events are published through the ONE transactional outbox (ADR-0005).
Installed != enabled != authorized: CRM routes authorize through
PolicyService like every other surface; module state never widens runtime
permissions (§32, INV-13).
"""

from typing import TYPE_CHECKING, Any

from .activities import ACTIVITY_MANAGE, ACTIVITY_READ, CrmActivityError, CrmActivityService

if TYPE_CHECKING:
    from .api import CRM_PREFIX, router_crm
from .contacts import CONTACT_MANAGE, CONTACT_READ, CrmContactError, CrmContactService
from .deals import (
    DEAL_MANAGE,
    DEAL_READ,
    CrmDealError,
    CrmDealService,
    resolve_expected_value,
)
from .leads import (
    LEAD_MANAGE,
    LEAD_READ,
    CrmLeadError,
    CrmLeadNotFoundError,
    CrmLeadService,
    CrmLeadStateError,
)
from .manifest import CRM_DISPLAY_NAME, CRM_EVENTS, CRM_MANIFEST, CRM_MODULE_NAME, CRM_VERSION

__version__ = "0.1.0"

__all__ = [
    "ACTIVITY_MANAGE",
    "ACTIVITY_READ",
    "CONTACT_MANAGE",
    "CONTACT_READ",
    "CRM_DISPLAY_NAME",
    "CRM_EVENTS",
    "CRM_MANIFEST",
    "CRM_MODULE_NAME",
    "CRM_PREFIX",
    "CRM_VERSION",
    "DEAL_MANAGE",
    "DEAL_READ",
    "LEAD_MANAGE",
    "LEAD_READ",
    "CrmActivityError",
    "CrmActivityService",
    "CrmContactError",
    "CrmContactService",
    "CrmDealError",
    "CrmDealService",
    "CrmLeadError",
    "CrmLeadNotFoundError",
    "CrmLeadService",
    "CrmLeadStateError",
    "resolve_expected_value",
    "router_crm",
]


def __getattr__(name: str) -> Any:
    """Load HTTP adapters only when explicitly requested by a deployment."""
    if name in ("CRM_PREFIX", "router_crm"):
        from . import api

        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
