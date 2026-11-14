"""CRM activity service — §30 Phase 3 (logged interactions).

Subjects are bounded to THIS module's aggregates (deal | contact | lead) by
the CHECK + dual composite FK pattern ADR-0020 §5 permits: the subject type
is data, but the reference can never point outside CRM or outside the tenant.
Exactly one subject reference is populated per activity.
"""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

from .events import emit_crm_event

ACTIVITY_READ = "corebase.crm.activity.read"
ACTIVITY_MANAGE = "corebase.crm.activity.manage"

_SUBJECT_COLUMNS = {
    "deal": "subject_deal_id",
    "contact": "subject_contact_id",
    "lead": "subject_lead_id",
}


class CrmActivityError(ValueError):
    """An activity request violates the CRM activity contract."""


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int) -> str:
    if not value or not value.strip():
        raise CrmActivityError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise CrmActivityError(f"{field} exceeds {max_length} characters")
    return value


def validate_subject_type(subject_type: str) -> str:
    """The subject vocabulary is CLOSED and bounded to this module (ADR-0020
    §5): no open polymorphism, ever. Unknown types fail before any I/O."""
    if subject_type not in _SUBJECT_COLUMNS:
        raise CrmActivityError(f"subject_type must be one of {sorted(_SUBJECT_COLUMNS)}")
    return subject_type


class CrmActivityService:
    """Interaction log over CRM subjects."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def log_activity(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        subject_type: str,
        subject_id: UUID,
        subject_title: str,
        kind: str = "note",
        body: str | None = None,
        owner_user_id: UUID | None = None,
    ) -> UUID:
        _require(policy, ACTIVITY_MANAGE)
        subject_type = validate_subject_type(subject_type)
        subject_title = _check_text(subject_title, field="subject_title", max_length=300)
        kind = _check_text(kind, field="kind", max_length=50)
        if body is not None:
            body = _check_text(body, field="body", max_length=5000)

        subject_col = _SUBJECT_COLUMNS[subject_type]
        # The subject must exist and be visible in THIS tenant (RLS scopes the
        # probe; the composite FK in migration 0007 makes cross-tenant
        # subjects structurally impossible even if this probe were bypassed).
        probe = (
            await self._session.execute(
                text(f"SELECT 1 FROM crm_{subject_type}s WHERE id = :sid"),
                {"sid": str(subject_id)},
            )
        ).first()
        if probe is None:
            # Note: crm_deal -> crm_deals, crm_contact -> crm_contacts,
            # crm_lead -> crm_leads (the f-string pluralization is exact).
            raise CrmActivityError(f"referenced {subject_type} not found in this tenant")

        activity_id = uuid4()
        await self._session.execute(
            text(
                f"INSERT INTO crm_activities"
                f" (id, tenant_id, subject_type, {subject_col}, kind, subject_title,"
                f" body, owner_user_id)"
                f" VALUES (:id, :tid, :stype, :sid, :kind, :title, :body, :oid)"
            ),
            {
                "id": str(activity_id),
                "tid": str(tenant_id),
                "stype": subject_type,
                "sid": str(subject_id),
                "kind": kind,
                "title": subject_title,
                "body": body,
                "oid": str(owner_user_id) if owner_user_id else None,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.crm.activity_logged",
            resource_type="crm_activity",
            resource_id=str(activity_id),
            context={"subject_type": subject_type, "subject_id": str(subject_id)},
        )
        await emit_crm_event(
            self._session,
            name="crm.activity.logged",
            tenant_id=tenant_id,
            actor=actor,
            payload={
                "activity_id": str(activity_id),
                "subject_type": subject_type,
                "subject_id": str(subject_id),
            },
        )
        return activity_id

    async def list_activities(
        self,
        *,
        subject_type: str,
        subject_id: UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        subject_type = validate_subject_type(subject_type)
        subject_col = _SUBJECT_COLUMNS[subject_type]
        rows = (
            await self._session.execute(
                text(
                    f"SELECT id, subject_type, {subject_col}, kind, subject_title, body,"
                    f" owner_user_id, created_at FROM crm_activities"
                    f" WHERE {subject_col} = :sid"
                    f" ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"sid": str(subject_id), "limit": limit, "offset": offset},
            )
        ).all()
        return [
            {
                "id": str(r[0]),
                "subject_type": str(r[1]),
                "subject_id": str(r[2]) if r[2] is not None else None,
                "kind": str(r[3]),
                "subject_title": str(r[4]),
                "body": r[5],
                "owner_user_id": str(r[6]) if r[6] is not None else None,
                "created_at": str(r[7]),
            }
            for r in rows
        ]


__all__ = [
    "ACTIVITY_MANAGE",
    "ACTIVITY_READ",
    "CrmActivityError",
    "CrmActivityService",
    "validate_subject_type",
]
