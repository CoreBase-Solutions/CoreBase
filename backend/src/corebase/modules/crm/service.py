"""CRM domain services (deals pipeline & customer activities)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.policy import Actor, PolicyService
from corebase.modules.crm.models import CrmActivity, CrmDeal
from corebase.modules.crm.schemas import ActivityCreate, DealCreate, DealUpdate

MAX_PAGE_LIMIT = 100


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_deals(
    session: AsyncSession,
    actor: Actor,
    *,
    stage: str | None = None,
    party_id: UUID | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[CrmDeal], int]:
    await PolicyService.require(session, actor, "crm.deal.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if stage:
        filters.append(CrmDeal.stage == stage)
    if party_id is not None:
        filters.append(CrmDeal.party_id == party_id)
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        filters.append(CrmDeal.title.ilike(pattern, escape="\\"))

    total = int((await session.scalar(select(func.count(CrmDeal.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(CrmDeal)
                .where(*filters)
                .order_by(CrmDeal.created_at.desc(), CrmDeal.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_deal(session: AsyncSession, actor: Actor, data: DealCreate) -> CrmDeal:
    await PolicyService.require(session, actor, "crm.deal.write")
    party = await session.get(Party, data.party_id)
    if party is None or not party.is_active:
        raise NotFoundError("Active customer party not found.")

    deal = CrmDeal(
        tenant_id=actor.tenant_id,
        party_id=data.party_id,
        owner_id=actor.user_id,
        title=data.title,
        stage=data.stage,
        amount=parse_exact_decimal(data.amount).quantize(MONEY_SCALE),
        currency=data.currency,
        expected_close_date=data.expected_close_date,
        notes=data.notes,
    )
    session.add(deal)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="crm.deal.created",
        resource_type="crm_deal",
        resource_id=deal.id,
        payload={"title": deal.title, "stage": deal.stage, "amount": format(deal.amount, "f")},
    )
    await session.commit()
    return deal


async def update_deal(
    session: AsyncSession,
    actor: Actor,
    deal_id: UUID,
    data: DealUpdate,
) -> CrmDeal:
    await PolicyService.require(session, actor, "crm.deal.write")
    deal = await session.scalar(select(CrmDeal).where(CrmDeal.id == deal_id).with_for_update())
    if deal is None:
        raise NotFoundError("Deal not found.")
    if deal.version != data.version:
        raise ConflictError("Deal was modified concurrently; reload and retry.")

    changes: dict[str, object] = {}
    if data.title is not None:
        deal.title = data.title
        changes["title"] = data.title
    if data.stage is not None:
        deal.stage = data.stage
        changes["stage"] = data.stage
    if data.amount is not None:
        deal.amount = parse_exact_decimal(data.amount).quantize(MONEY_SCALE)
        changes["amount"] = format(deal.amount, "f")
    if data.currency is not None:
        deal.currency = data.currency
        changes["currency"] = data.currency
    if data.expected_close_date is not None:
        deal.expected_close_date = data.expected_close_date
        changes["expected_close_date"] = data.expected_close_date.isoformat()
    if data.notes is not None:
        deal.notes = data.notes
        changes["notes"] = data.notes
    deal.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="crm.deal.updated",
        resource_type="crm_deal",
        resource_id=deal.id,
        payload={"version": deal.version, "changes": changes},
    )
    await session.commit()
    return deal


async def list_activities(
    session: AsyncSession,
    actor: Actor,
    *,
    party_id: UUID | None = None,
    deal_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[CrmActivity], int]:
    await PolicyService.require(session, actor, "crm.deal.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if party_id is not None:
        filters.append(CrmActivity.party_id == party_id)
    if deal_id is not None:
        filters.append(CrmActivity.deal_id == deal_id)

    total = int((await session.scalar(select(func.count(CrmActivity.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(CrmActivity)
                .where(*filters)
                .order_by(CrmActivity.created_at.desc(), CrmActivity.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_activity(
    session: AsyncSession,
    actor: Actor,
    data: ActivityCreate,
) -> CrmActivity:
    await PolicyService.require(session, actor, "crm.deal.write")
    if await session.get(Party, data.party_id) is None:
        raise NotFoundError("Party not found.")
    if data.deal_id is not None:
        deal = await session.get(CrmDeal, data.deal_id)
        if deal is None or deal.party_id != data.party_id:
            raise NotFoundError("Deal not found for this party.")

    activity = CrmActivity(
        tenant_id=actor.tenant_id,
        party_id=data.party_id,
        deal_id=data.deal_id,
        author_id=actor.user_id,
        kind=data.kind,
        summary=data.summary,
        body=data.body,
    )
    session.add(activity)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="crm.activity.created",
        resource_type="crm_activity",
        resource_id=activity.id,
        payload={"party_id": str(data.party_id), "kind": data.kind},
    )
    await session.commit()
    return activity
