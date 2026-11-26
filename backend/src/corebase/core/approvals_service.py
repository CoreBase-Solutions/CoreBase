"""Platform Approval primitive service (enforces requester != decider)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, ForbiddenError, NotFoundError
from corebase.core.models import Approval, Company
from corebase.core.policy import Actor, PolicyService

MAX_PAGE_LIMIT = 100


async def list_approvals(
    session: AsyncSession,
    actor: Actor,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Approval], int]:
    await PolicyService.require(session, actor, "core.approval.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters = []
    if status:
        filters.append(Approval.status == status)

    total = int((await session.scalar(select(func.count(Approval.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(Approval)
                .where(*filters)
                .order_by(Approval.created_at.desc(), Approval.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def request_approval(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID,
    resource_type: str,
    resource_id: str,
    resource_version: int,
    action: str,
) -> Approval:
    """Create (or idempotently reuse) a pending/approved request for a resource revision."""
    await PolicyService.require(session, actor, "core.approval.request", company_id=company_id)
    if await session.get(Company, company_id) is None:
        raise NotFoundError("Company not found.")

    existing = await session.scalar(
        select(Approval)
        .where(
            Approval.company_id == company_id,
            Approval.resource_type == resource_type,
            Approval.resource_id == resource_id,
            Approval.resource_version == resource_version,
            Approval.action == action,
            Approval.status.in_(("pending", "approved")),
        )
        .with_for_update()
    )
    if existing is not None:
        return existing

    approval = Approval(
        tenant_id=actor.tenant_id,
        company_id=company_id,
        resource_type=resource_type.strip(),
        resource_id=resource_id.strip(),
        resource_version=resource_version,
        action=action.strip(),
        status="pending",
        requested_by=actor.user_id,
    )
    session.add(approval)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.approval.requested",
        resource_type="approval",
        resource_id=approval.id,
        payload={
            "target_type": approval.resource_type,
            "target_id": approval.resource_id,
            "target_version": approval.resource_version,
            "target_action": approval.action,
        },
    )
    await session.commit()
    return approval


async def decide_approval(
    session: AsyncSession,
    actor: Actor,
    *,
    approval_id: UUID,
    decision: Literal["approved", "rejected"],
    note: str | None = None,
) -> Approval:
    approval = await session.scalar(
        select(Approval).where(Approval.id == approval_id).with_for_update()
    )
    if approval is None:
        raise NotFoundError("Approval request not found.")

    await PolicyService.require(
        session, actor, "core.approval.decide", company_id=approval.company_id
    )

    if approval.status != "pending":
        raise ConflictError(f"Approval request is already '{approval.status}'.")
    if approval.requested_by == actor.user_id:
        raise ForbiddenError("Requester cannot decide their own approval request.")

    approval.status = decision
    approval.decided_by = actor.user_id
    approval.decision_note = note.strip() if note else None
    approval.decided_at = datetime.now(UTC)

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action=f"core.approval.{decision}",
        resource_type="approval",
        resource_id=approval.id,
        payload={"note": approval.decision_note},
    )
    await session.commit()
    return approval
