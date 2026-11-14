"""CRM → Business Foundation bridge (§6.2, §28 — the module/foundation join).

The ONLY sanctioned way CRM touches identity: it calls the Foundation's
public ``PartyService`` inside the caller's tenant-scoped session. The
Foundation's authorization choke point stays in force — qualification
therefore demands BOTH the CRM permission (checked by the lead service) AND
the Foundation's ``corebase.foundation.parties.manage`` (checked here, by
the Foundation itself). No deep imports, no raw ``parties`` writes from CRM,
no bypass of Foundation invariants.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from corebase_business_foundation import PartyService
from corebase_core import AuditService, PolicyService

#: The Foundation permission qualification additionally requires (the
#: Foundation demands it itself — this constant is documentation for callers
#: and tests, not a second enforcement path).
REQUIRED_FOUNDATION_PERMISSION = "corebase.foundation.parties.manage"


async def create_person_party(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    policy: PolicyService,
    audit: AuditService,
    actor_id: str,
    name: str,
) -> UUID:
    """Create a person Party through the Foundation's public service.

    Authorization happens inside PartyService (its own choke point). The
    Foundation audit event (``corebase.party.created``) plus the CRM audit
    event (``corebase.crm.lead_qualified``) together tell the whole story
    without duplicating either.
    """
    return await PartyService(session).create_party(
        tenant_id=tenant_id,
        policy=policy,
        party_kind="person",
        name=name,
        audit=audit,
        actor_id=actor_id,
    )


__all__ = ["REQUIRED_FOUNDATION_PERMISSION", "create_person_party"]
