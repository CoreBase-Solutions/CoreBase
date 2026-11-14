"""CRM lead service — §30 Phase 3 (raw prospects; qualification creates
Party identity + a contact via the Business Foundation).

The qualification act is the ADR-0021 seam in action: a lead is NOT identity.
Qualifying creates a person Party (Foundation) plus a CRM contact anchored to
it, records both on the lead, and emits ``crm.lead.qualified``. The one-way
lifecycle (open → qualified | disqualified) is enforced by CHECK constraints
in migration 0007, not just application code.
"""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

from .contacts import CrmContactError, CrmContactService
from .events import emit_crm_event
from .parties_bridge import create_person_party

LEAD_READ = "corebase.crm.lead.read"
LEAD_MANAGE = "corebase.crm.lead.manage"

_MAX_TEXT = 300


class CrmLeadError(ValueError):
    """A lead request violates the CRM lead contract."""


class CrmLeadNotFoundError(CrmLeadError):
    """Referenced lead is invisible in this tenant (no cross-tenant oracle)."""


class CrmLeadStateError(CrmLeadError):
    """The lead is not in the state the request requires (409 semantics)."""


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise CrmLeadError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise CrmLeadError(f"{field} exceeds {max_length} characters")
    return value


class CrmLeadService:
    """Lead capture and qualification."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_lead(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        display_name: str,
        source: str | None = None,
        owner_user_id: UUID | None = None,
    ) -> UUID:
        _require(policy, LEAD_MANAGE)
        display_name = _check_text(display_name, field="display_name")
        if source is not None:
            source = _check_text(source, field="source", max_length=100)
        lead_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO crm_leads (id, tenant_id, display_name, source, owner_user_id,"
                " status) VALUES (:id, :tid, :dn, :src, :oid, 'open')"
            ),
            {
                "id": str(lead_id),
                "tid": str(tenant_id),
                "dn": display_name,
                "src": source,
                "oid": str(owner_user_id) if owner_user_id else None,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.crm.lead_created",
            resource_type="crm_lead",
            resource_id=str(lead_id),
        )
        await emit_crm_event(
            self._session,
            name="crm.lead.created",
            tenant_id=tenant_id,
            actor=actor,
            payload={"lead_id": str(lead_id), "display_name": display_name},
        )
        return lead_id

    async def get_lead(self, lead_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(
                    "SELECT id, display_name, source, status, party_id, contact_id,"
                    " owner_user_id, qualified_at, disqualified_at, created_at"
                    " FROM crm_leads WHERE id = :lid"
                ),
                {"lid": str(lead_id)},
            )
        ).first()
        if row is None:
            return None
        return {
            "id": str(row[0]),
            "display_name": str(row[1]),
            "source": row[2],
            "status": str(row[3]),
            "party_id": str(row[4]) if row[4] is not None else None,
            "contact_id": str(row[5]) if row[5] is not None else None,
            "owner_user_id": str(row[6]) if row[6] is not None else None,
            "qualified_at": str(row[7]) if row[7] is not None else None,
            "disqualified_at": str(row[8]) if row[8] is not None else None,
            "created_at": str(row[9]),
        }

    async def list_leads(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, display_name, source, status, party_id, contact_id,"
                    " owner_user_id, qualified_at, disqualified_at, created_at"
                    " FROM crm_leads ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": limit, "offset": offset},
            )
        ).all()
        return [self._row_to_dict(r) for r in rows]

    @staticmethod
    def _row_to_dict(r: Any) -> dict[str, Any]:
        return {
            "id": str(r[0]),
            "display_name": str(r[1]),
            "source": r[2],
            "status": str(r[3]),
            "party_id": str(r[4]) if r[4] is not None else None,
            "contact_id": str(r[5]) if r[5] is not None else None,
            "owner_user_id": str(r[6]) if r[6] is not None else None,
            "qualified_at": str(r[7]) if r[7] is not None else None,
            "disqualified_at": str(r[8]) if r[8] is not None else None,
            "created_at": str(r[9]),
        }

    async def qualify_lead(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        lead_id: UUID,
    ) -> dict[str, Any]:
        """Qualify an open lead: create Party identity + a contact (ADR-0021).

        Returns ``{"party_id", "contact_id"}``. The lead transitions
        open → qualified (one-way, CHECK-enforced) and the conversion is
        audited + published as ``crm.lead.qualified``.
        """
        _require(policy, LEAD_MANAGE)
        row = (
            await self._session.execute(
                text("SELECT status, display_name, owner_user_id FROM crm_leads WHERE id = :lid"),
                {"lid": str(lead_id)},
            )
        ).first()
        if row is None:
            raise CrmLeadNotFoundError("lead not found")
        status, display_name = str(row[0]), str(row[1])
        if status != "open":
            raise CrmLeadStateError(f"lead is {status}, not open")

        # Foundation identity first, then the CRM contact anchored to it.
        party_id = await create_person_party(
            self._session,
            tenant_id=tenant_id,
            policy=policy,
            audit=audit,
            actor_id=actor_id,
            name=display_name,
        )
        contacts = CrmContactService(self._session)
        try:
            contact_id = await contacts.create_contact(
                tenant_id=tenant_id,
                policy=policy,
                audit=audit,
                actor_id=actor_id,
                party_id=party_id,
                display_name=display_name,
            )
        except CrmContactError as exc:
            raise CrmLeadError(f"qualification failed: {exc}") from exc

        result = await self._session.execute(
            text(
                "UPDATE crm_leads SET status = 'qualified', party_id = :pid,"
                " contact_id = :cid, qualified_at = NOW()"
                " WHERE id = :lid AND status = 'open'"
            ),
            {"pid": str(party_id), "cid": str(contact_id), "lid": str(lead_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise CrmLeadStateError("lead no longer open (concurrent transition)")

        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.crm.lead_qualified",
            resource_type="crm_lead",
            resource_id=str(lead_id),
            context={"party_id": str(party_id), "contact_id": str(contact_id)},
        )
        await emit_crm_event(
            self._session,
            name="crm.lead.qualified",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "lead_id": str(lead_id),
                "party_id": str(party_id),
                "contact_id": str(contact_id),
            },
        )
        return {"party_id": str(party_id), "contact_id": str(contact_id)}

    async def disqualify_lead(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        lead_id: UUID,
        reason: str,
    ) -> None:
        _require(policy, LEAD_MANAGE)
        _check_text(reason, field="reason", max_length=500)
        result = await self._session.execute(
            text(
                "UPDATE crm_leads SET status = 'disqualified', disqualified_at = NOW()"
                " WHERE id = :lid AND status = 'open'"
            ),
            {"lid": str(lead_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise CrmLeadNotFoundError("lead not found or no longer open")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.crm.lead_disqualified",
            resource_type="crm_lead",
            resource_id=str(lead_id),
            context={"reason": reason},
        )
        await emit_crm_event(
            self._session,
            name="crm.lead.disqualified",
            tenant_id=tenant_id,
            actor=actor,
            payload={"lead_id": str(lead_id), "reason": reason},
        )


__all__ = [
    "LEAD_MANAGE",
    "LEAD_READ",
    "CrmLeadError",
    "CrmLeadNotFoundError",
    "CrmLeadService",
    "CrmLeadStateError",
]
