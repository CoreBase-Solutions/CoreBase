"""Helpdesk-owned complete-record aggregates, protected by ticket read authority."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from corebase_core import SecurityContext, get_settings, require_permission, tenant_session

router = APIRouter(tags=["helpdesk"])


class StatusCount(BaseModel):
    label: str
    count: int


class Summary(BaseModel):
    tickets: int
    unresolved: int
    unassigned: int
    urgent: int
    statuses: list[StatusCount]


@router.get("/summary", response_model=Summary, operation_id="getHelpdeskSummary")
async def summary(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.helpdesk.ticket.read"))],
) -> Summary:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        row = (
            await session.execute(
                text(
                    "SELECT count(*), count(*) FILTER (WHERE status IN "
                    "('open','in_progress','pending_requester')), count(*) FILTER (WHERE "
                    "status IN ('open','in_progress','pending_requester') AND "
                    "assigned_user_id IS NULL AND assigned_team_id IS NULL), count(*) "
                    "FILTER (WHERE status IN ('open','in_progress','pending_requester') "
                    "AND priority = 'urgent') FROM helpdesk_tickets"
                )
            )
        ).one()
        groups = (
            await session.execute(
                text(
                    "SELECT status, count(*) FROM helpdesk_tickets GROUP BY status ORDER BY status"
                )
            )
        ).all()
    return Summary(
        tickets=int(row[0]),
        unresolved=int(row[1]),
        unassigned=int(row[2]),
        urgent=int(row[3]),
        statuses=[StatusCount(label=str(r[0]), count=int(r[1])) for r in groups],
    )
