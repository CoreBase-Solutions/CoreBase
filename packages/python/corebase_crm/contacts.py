"""CRM contact service — §30 Phase 3 (contacts on Foundation Party identity).

Conventions inherited from the platform (identical to the Foundation):
- authorization ONLY through PolicyService.require (the ONE choke point);
- every mutation audited through the ONE AuditService;
- all access runs inside the caller's tenant-scoped session (RLS boundary;
  composite FKs are the integrity boundary — ADR-0020);
- lifecycle is deactivate/reactivate, never delete;
- the referenced Party must be active and visible in THIS tenant.
"""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

CONTACT_READ = "corebase.crm.contact.read"
CONTACT_MANAGE = "corebase.crm.contact.manage"

_MAX_TEXT = 300


class CrmContactError(ValueError):
    """A contact request violates the CRM contact contract."""


class CrmContactNotFoundError(CrmContactError):
    """Referenced contact is invisible in this tenant (no cross-tenant oracle)."""


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise CrmContactError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise CrmContactError(f"{field} exceeds {max_length} characters")
    return value


async def _require_active_party(session: AsyncSession, party_id: UUID) -> None:
    """Referenced identity must exist AND be active in THIS tenant."""
    active = (
        await session.execute(
            text("SELECT 1 FROM parties WHERE id = :pid AND deactivated_at IS NULL"),
            {"pid": str(party_id)},
        )
    ).first()
    if active is None:
        # RLS makes other-tenant and absent indistinguishable (no oracle).
        raise CrmContactError("referenced party not found in this tenant")


class CrmContactService:
    """Contact people (person Parties) that a company talks to."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_contact(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        party_id: UUID,
        display_name: str,
        account_party_id: UUID | None = None,
        owner_user_id: UUID | None = None,
    ) -> UUID:
        _require(policy, CONTACT_MANAGE)
        display_name = _check_text(display_name, field="display_name")
        await _require_active_party(self._session, party_id)
        if account_party_id is not None:
            await _require_active_party(self._session, account_party_id)
        contact_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO crm_contacts"
                " (id, tenant_id, party_id, owner_user_id, display_name, account_party_id)"
                " VALUES (:id, :tid, :pid, :oid, :dn, :acc)"
            ),
            {
                "id": str(contact_id),
                "tid": str(tenant_id),
                "pid": str(party_id),
                "oid": str(owner_user_id) if owner_user_id else None,
                "dn": display_name,
                "acc": str(account_party_id) if account_party_id else None,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.crm.contact_created",
            resource_type="crm_contact",
            resource_id=str(contact_id),
            context={"party_id": str(party_id)},
        )
        return contact_id

    async def get_contact(self, contact_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(
                    "SELECT id, party_id, display_name, account_party_id, owner_user_id,"
                    " deactivated_at, created_at FROM crm_contacts WHERE id = :cid"
                ),
                {"cid": str(contact_id)},
            )
        ).first()
        if row is None:
            return None
        return {
            "id": str(row[0]),
            "party_id": str(row[1]),
            "display_name": str(row[2]),
            "account_party_id": str(row[3]) if row[3] is not None else None,
            "owner_user_id": str(row[4]) if row[4] is not None else None,
            "deactivated": row[5] is not None,
            "created_at": str(row[6]),
        }

    async def list_contacts(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        related_party_id: UUID | None = None,
        q: str = "",
        active: bool | None = None,
        newest: bool = False,
    ) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, party_id, display_name, account_party_id, owner_user_id,"
                    " deactivated_at, created_at FROM crm_contacts"
                    " WHERE (CAST(:party AS uuid) IS NULL OR party_id = CAST(:party AS uuid)"
                    " OR account_party_id = CAST(:party AS uuid))"
                    " AND strpos(lower(display_name), lower(:q)) > 0"
                    " AND (CAST(:active AS boolean) IS NULL OR (deactivated_at IS NULL) = :active)"
                    + (
                        " ORDER BY created_at DESC, id DESC"
                        if newest
                        else " ORDER BY created_at ASC, id ASC"
                    )
                    + " LIMIT :limit OFFSET :offset"
                ),
                {
                    "limit": limit,
                    "offset": offset,
                    "party": str(related_party_id) if related_party_id else None,
                    "q": q,
                    "active": active,
                },
            )
        ).all()
        return [
            {
                "id": str(r[0]),
                "party_id": str(r[1]),
                "display_name": str(r[2]),
                "account_party_id": str(r[3]) if r[3] is not None else None,
                "owner_user_id": str(r[4]) if r[4] is not None else None,
                "deactivated": r[5] is not None,
                "created_at": str(r[6]),
            }
            for r in rows
        ]

    async def deactivate_contact(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        contact_id: UUID,
    ) -> None:
        _require(policy, CONTACT_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE crm_contacts SET deactivated_at = NOW()"
                " WHERE id = :cid AND deactivated_at IS NULL"
            ),
            {"cid": str(contact_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise CrmContactNotFoundError("contact not found or already deactivated")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.crm.contact_deactivated",
            resource_type="crm_contact",
            resource_id=str(contact_id),
        )


__all__ = [
    "CONTACT_MANAGE",
    "CONTACT_READ",
    "CrmContactError",
    "CrmContactNotFoundError",
    "CrmContactService",
]
