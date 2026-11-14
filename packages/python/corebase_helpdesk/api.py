"""Helpdesk HTTP API — Specification V9 §22, mounted by outer main.py (composition root).

Conventions:
- Session auth through get_security_context
- Server-authoritative tenancy and user identity
- Closed extra="forbid" Pydantic schemas (INV-15)
- Every route authorizes through PolicyService / require_permission
- Standard pagination (Page dependency)
- Domain errors mapped via map_helpdesk_error (never 500)
- Concrete named Pydantic response models across all 17 endpoints
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status

from corebase_contracts import Actor
from corebase_core import (
    Page,
    PolicyService,
    SecurityContext,
    get_policy,
    get_security_context,
    get_settings,
    require_permission,
    tenant_session,
)

from .errors import map_helpdesk_error
from .reporting import router as reporting_router
from .schemas import (
    ResolutionCycleResponse,
    SlaPolicyCreateBody,
    SlaPolicyResponse,
    SlaRuleResponse,
    TeamCreateBody,
    TeamMemberAddBody,
    TeamMemberResponse,
    TeamResponse,
    TicketAssignBody,
    TicketAssignmentResponse,
    TicketCreateBody,
    TicketCreateResult,
    TicketDetailResponse,
    TicketMessageCreateBody,
    TicketMessageResponse,
    TicketReopenBody,
    TicketReopenResponse,
    TicketSummaryResponse,
    TicketTransitionBody,
    TicketUpdateBody,
)
from .services import (
    HelpdeskSlaService,
    HelpdeskTeamService,
    HelpdeskTicketService,
    _utcnow,
    compute_cycle_resolution_sla,
    compute_first_response_sla,
)

HELPDESK_PREFIX = "/helpdesk"

router_helpdesk = APIRouter(prefix=HELPDESK_PREFIX, tags=["helpdesk"])
router_helpdesk.include_router(reporting_router)


def _actor(ctx: SecurityContext) -> Actor:
    return ctx.actor


# ==============================================================================
# Ticket Endpoints (1-8)
# ==============================================================================


@router_helpdesk.post(
    "/tickets",
    response_model=TicketCreateResult,
    status_code=status.HTTP_201_CREATED,
    operation_id="createTicket",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.write"))],
)
async def create_ticket(
    body: TicketCreateBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> TicketCreateResult:
    """Create a new ticket with durable idempotency (DEF-01, DEF-05)."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTicketService(session)
            ticket, status_code = await service.create_ticket(
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                actor=_actor(ctx),
                idempotency_key=idempotency_key,
                body=body,
            )
            response.status_code = status_code
            return TicketCreateResult(
                id=ticket.id,
                company_id=ticket.company_id,
                ticket_number=ticket.ticket_number,
                created_at=ticket.created_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.get(
    "/tickets/{id}",
    response_model=TicketDetailResponse,
    operation_id="getTicket",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.read"))],
)
async def get_ticket(
    id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> TicketDetailResponse:
    """Get full ticket details including derived SLA condition."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = HelpdeskTicketService(session)
            ticket = await service.get_ticket(tenant_id=ctx.tenant_id, ticket_id=id)
            sla_cond = compute_first_response_sla(
                ticket.first_response_due_at, ticket.first_responded_at, _utcnow()
            )
            return TicketDetailResponse(
                id=ticket.id,
                company_id=ticket.company_id,
                ticket_number=ticket.ticket_number,
                title=ticket.title,
                description=ticket.description,
                status=ticket.status,
                priority=ticket.priority,
                source_channel=ticket.source_channel,
                customer_party_id=ticket.customer_party_id,
                contact_party_id=ticket.contact_party_id,
                assigned_team_id=ticket.assigned_team_id,
                assigned_user_id=ticket.assigned_user_id,
                sla_policy_id=ticket.sla_policy_id,
                first_response_target_seconds=ticket.first_response_target_seconds,
                first_response_due_at=ticket.first_response_due_at,
                first_responded_at=ticket.first_responded_at,
                first_response_sla=sla_cond,
                created_at=ticket.created_at,
                updated_at=ticket.updated_at,
                closed_at=ticket.closed_at,
                cancelled_at=ticket.cancelled_at,
                last_reopened_at=ticket.last_reopened_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.get(
    "/tickets",
    response_model=list[TicketSummaryResponse],
    operation_id="listTickets",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.read"))],
)
async def list_tickets(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
    company_id: Annotated[UUID | None, Query()] = None,
    status: Literal["open", "in_progress", "pending_requester", "resolved", "closed", "cancelled"]
    | None = None,
    priority: Literal["low", "medium", "high", "urgent"] | None = None,
    assigned_user_id: Annotated[UUID | None, Query()] = None,
    assigned_team_id: Annotated[UUID | None, Query()] = None,
    customer_party_id: Annotated[UUID | None, Query()] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    unassigned: bool = False,
    newest: bool = True,
) -> list[TicketSummaryResponse]:
    """List tickets for a company with filters."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = HelpdeskTicketService(session)
            tickets = await service.list_tickets(
                tenant_id=ctx.tenant_id,
                company_id=company_id,
                status=status,
                priority=priority,
                assigned_user_id=assigned_user_id,
                assigned_team_id=assigned_team_id,
                customer_party_id=customer_party_id,
                q=q,
                unassigned=unassigned,
                newest=newest,
                limit=page.limit,
                offset=page.offset,
            )
            return [
                TicketSummaryResponse(
                    id=t.id,
                    company_id=t.company_id,
                    ticket_number=t.ticket_number,
                    title=t.title,
                    status=t.status,
                    priority=t.priority,
                    customer_party_id=t.customer_party_id,
                    assigned_team_id=t.assigned_team_id,
                    assigned_user_id=t.assigned_user_id,
                    created_at=t.created_at,
                    updated_at=t.updated_at,
                )
                for t in tickets
            ]
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.patch(
    "/tickets/{id}",
    response_model=TicketDetailResponse,
    operation_id="patchTicket",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.write"))],
)
async def patch_ticket(
    id: UUID,
    body: TicketUpdateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> TicketDetailResponse:
    """Update ticket metadata (DEF-02: priority updates do NOT recalculate SLA)."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTicketService(session)
            ticket = await service.update_ticket_metadata(
                tenant_id=ctx.tenant_id,
                ticket_id=id,
                body=body,
                actor=_actor(ctx),
            )
            sla_cond = compute_first_response_sla(
                ticket.first_response_due_at, ticket.first_responded_at, _utcnow()
            )
            return TicketDetailResponse(
                id=ticket.id,
                company_id=ticket.company_id,
                ticket_number=ticket.ticket_number,
                title=ticket.title,
                description=ticket.description,
                status=ticket.status,
                priority=ticket.priority,
                source_channel=ticket.source_channel,
                customer_party_id=ticket.customer_party_id,
                contact_party_id=ticket.contact_party_id,
                assigned_team_id=ticket.assigned_team_id,
                assigned_user_id=ticket.assigned_user_id,
                sla_policy_id=ticket.sla_policy_id,
                first_response_target_seconds=ticket.first_response_target_seconds,
                first_response_due_at=ticket.first_response_due_at,
                first_responded_at=ticket.first_responded_at,
                first_response_sla=sla_cond,
                created_at=ticket.created_at,
                updated_at=ticket.updated_at,
                closed_at=ticket.closed_at,
                cancelled_at=ticket.cancelled_at,
                last_reopened_at=ticket.last_reopened_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.post(
    "/tickets/{id}/assign",
    response_model=TicketAssignmentResponse,
    operation_id="assignTicket",
    dependencies=[Depends(require_permission("corebase.helpdesk.assignment.write"))],
)
async def assign_ticket(
    id: UUID,
    body: TicketAssignBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> TicketAssignmentResponse:
    """Assign ticket to a team and/or user."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTicketService(session)
            ticket = await service.assign_ticket(
                tenant_id=ctx.tenant_id,
                ticket_id=id,
                body=body,
                actor=_actor(ctx),
            )
            return TicketAssignmentResponse(
                ticket_id=ticket.id,
                assigned_team_id=ticket.assigned_team_id,
                assigned_user_id=ticket.assigned_user_id,
                updated_at=ticket.updated_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.post(
    "/tickets/{id}/transition",
    response_model=TicketDetailResponse,
    operation_id="transitionTicket",
    dependencies=[Depends(require_permission("corebase.helpdesk.transition.write"))],
)
async def transition_ticket(
    id: UUID,
    body: TicketTransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> TicketDetailResponse:
    """Transition ticket state governed by FSM (Specification V9 §12.2)."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTicketService(session)
            ticket = await service.transition_ticket(
                tenant_id=ctx.tenant_id,
                ticket_id=id,
                body=body,
                actor=_actor(ctx),
            )
            sla_cond = compute_first_response_sla(
                ticket.first_response_due_at, ticket.first_responded_at, _utcnow()
            )
            return TicketDetailResponse(
                id=ticket.id,
                company_id=ticket.company_id,
                ticket_number=ticket.ticket_number,
                title=ticket.title,
                description=ticket.description,
                status=ticket.status,
                priority=ticket.priority,
                source_channel=ticket.source_channel,
                customer_party_id=ticket.customer_party_id,
                contact_party_id=ticket.contact_party_id,
                assigned_team_id=ticket.assigned_team_id,
                assigned_user_id=ticket.assigned_user_id,
                sla_policy_id=ticket.sla_policy_id,
                first_response_target_seconds=ticket.first_response_target_seconds,
                first_response_due_at=ticket.first_response_due_at,
                first_responded_at=ticket.first_responded_at,
                first_response_sla=sla_cond,
                created_at=ticket.created_at,
                updated_at=ticket.updated_at,
                closed_at=ticket.closed_at,
                cancelled_at=ticket.cancelled_at,
                last_reopened_at=ticket.last_reopened_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.post(
    "/tickets/{id}/reopen",
    response_model=TicketReopenResponse,
    operation_id="reopenTicket",
    dependencies=[Depends(require_permission("corebase.helpdesk.transition.write"))],
)
async def reopen_ticket(
    id: UUID,
    body: TicketReopenBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> TicketReopenResponse:
    """Reopen a resolved ticket and create Cycle N+1 (DEF-10)."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTicketService(session)
            ticket, new_cycle = await service.reopen_ticket(
                tenant_id=ctx.tenant_id,
                ticket_id=id,
                reason=body.reason,
                actor=_actor(ctx),
            )
            return TicketReopenResponse(
                ticket_id=ticket.id,
                status=ticket.status,
                new_cycle_number=new_cycle.cycle_number,
                last_reopened_at=ticket.last_reopened_at,
                reopened_by_user_id=ctx.user_id,
                base_due_at=new_cycle.base_due_at,
                current_due_at=new_cycle.current_due_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.get(
    "/tickets/{id}/resolution-cycles",
    response_model=list[ResolutionCycleResponse],
    operation_id="listResolutionCycles",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.read"))],
)
async def list_resolution_cycles(
    id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> list[ResolutionCycleResponse]:
    """List resolution cycles for a ticket with evaluated SLA status."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = HelpdeskTicketService(session)
            cycles = await service.list_resolution_cycles(tenant_id=ctx.tenant_id, ticket_id=id)
            now = _utcnow()
            return [
                ResolutionCycleResponse(
                    id=c.id,
                    ticket_id=c.ticket_id,
                    cycle_number=c.cycle_number,
                    started_at=c.started_at,
                    resolution_target_seconds=c.resolution_target_seconds,
                    base_due_at=c.base_due_at,
                    current_due_at=c.current_due_at,
                    paused_at=c.paused_at,
                    accumulated_pause_seconds=c.accumulated_pause_seconds,
                    resolved_at=c.resolved_at,
                    resolution_summary=c.resolution_summary,
                    abandoned_at=c.abandoned_at,
                    abandon_reason=c.abandon_reason,
                    sla_status=compute_cycle_resolution_sla(
                        c.base_due_at, c.current_due_at, c.resolved_at, c.abandoned_at, now
                    ),
                    created_at=c.created_at,
                    updated_at=c.updated_at,
                )
                for c in cycles
            ]
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


# ==============================================================================
# Message Endpoints (9-10)
# ==============================================================================


@router_helpdesk.post(
    "/tickets/{id}/messages",
    response_model=TicketMessageResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="postTicketMessage",
)
async def post_ticket_message(
    id: UUID,
    body: TicketMessageCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> TicketMessageResponse:
    """Post a message or internal note to a ticket."""
    if body.message_type == "internal-note":
        policy.require("corebase.helpdesk.note.write")
    else:
        policy.require("corebase.helpdesk.message.write")

    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTicketService(session)
            msg = await service.post_message(
                tenant_id=ctx.tenant_id,
                ticket_id=id,
                body=body,
                recorded_by_user_id=ctx.user_id,
                actor=_actor(ctx),
            )
            return TicketMessageResponse(
                id=msg.id,
                ticket_id=msg.ticket_id,
                message_type=msg.message_type,
                recorded_by_user_id=msg.recorded_by_user_id,
                sender_party_id=msg.sender_party_id,
                body=msg.body,
                created_at=msg.created_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.get(
    "/tickets/{id}/messages",
    response_model=list[TicketMessageResponse],
    operation_id="listTicketMessages",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.read"))],
)
async def list_ticket_messages(
    id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> list[TicketMessageResponse]:
    """List messages for a ticket. Confidential internal notes filtered without note.read."""
    can_read_notes = policy.check("corebase.helpdesk.note.read").allowed
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = HelpdeskTicketService(session)
            messages = await service.list_messages(
                tenant_id=ctx.tenant_id, ticket_id=id, can_read_notes=can_read_notes
            )
            return [
                TicketMessageResponse(
                    id=m.id,
                    ticket_id=m.ticket_id,
                    message_type=m.message_type,
                    recorded_by_user_id=m.recorded_by_user_id,
                    sender_party_id=m.sender_party_id,
                    body=m.body,
                    created_at=m.created_at,
                )
                for m in messages
            ]
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


# ==============================================================================
# Team Endpoints (11-15)
# ==============================================================================


@router_helpdesk.post(
    "/teams",
    response_model=TeamResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createTeam",
    dependencies=[Depends(require_permission("corebase.helpdesk.team.write"))],
)
async def create_team(
    body: TeamCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> TeamResponse:
    """Create a support team for a company."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTeamService(session)
            team = await service.create_team(
                tenant_id=ctx.tenant_id,
                body=body,
                actor=_actor(ctx),
            )
            return TeamResponse(
                id=team.id,
                company_id=team.company_id,
                name=team.name,
                description=team.description,
                lead_user_id=team.lead_user_id,
                is_active=team.is_active,
                created_at=team.created_at,
                updated_at=team.updated_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.get(
    "/teams",
    response_model=list[TeamResponse],
    operation_id="listTeams",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.read"))],
)
async def list_teams(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    company_id: Annotated[UUID, Query()],
    page: Annotated[Page, Depends(Page)],
    is_active: Annotated[bool | None, Query()] = None,
) -> list[TeamResponse]:
    """List support teams for a company."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = HelpdeskTeamService(session)
            teams = await service.list_teams(
                tenant_id=ctx.tenant_id,
                company_id=company_id,
                is_active=is_active,
                limit=page.limit,
                offset=page.offset,
            )
            return [
                TeamResponse(
                    id=t.id,
                    company_id=t.company_id,
                    name=t.name,
                    description=t.description,
                    lead_user_id=t.lead_user_id,
                    is_active=t.is_active,
                    created_at=t.created_at,
                    updated_at=t.updated_at,
                )
                for t in teams
            ]
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.get(
    "/teams/{team_id}/members",
    response_model=list[TeamMemberResponse],
    operation_id="listTeamMembers",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.read"))],
)
async def list_team_members(
    team_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
    is_active: Annotated[bool | None, Query()] = None,
) -> list[TeamMemberResponse]:
    """List team members for a team (DEF-11). Anti-enumeration 404 if team not found."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = HelpdeskTeamService(session)
            members = await service.list_team_members(
                tenant_id=ctx.tenant_id,
                team_id=team_id,
                is_active=is_active,
                limit=page.limit,
                offset=page.offset,
            )
            return [
                TeamMemberResponse(
                    id=m.id,
                    team_id=m.team_id,
                    user_id=m.user_id,
                    is_active=m.is_active,
                    deactivated_at=m.deactivated_at,
                    created_at=m.created_at,
                    updated_at=m.updated_at,
                )
                for m in members
            ]
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.post(
    "/teams/{id}/members",
    response_model=TeamMemberResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="addTeamMember",
    dependencies=[Depends(require_permission("corebase.helpdesk.team.write"))],
)
async def add_team_member(
    id: UUID,
    body: TeamMemberAddBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> TeamMemberResponse:
    """Add or reactivate team member (DEF-06 concurrency discipline)."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTeamService(session)
            member, status_code = await service.add_or_reactivate_member(
                tenant_id=ctx.tenant_id,
                team_id=id,
                user_id=body.user_id,
                actor=_actor(ctx),
            )
            response.status_code = status_code
            return TeamMemberResponse(
                id=member.id,
                team_id=member.team_id,
                user_id=member.user_id,
                is_active=member.is_active,
                deactivated_at=member.deactivated_at,
                created_at=member.created_at,
                updated_at=member.updated_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.post(
    "/teams/{id}/members/{user_id}/deactivate",
    response_model=TeamMemberResponse,
    operation_id="deactivateTeamMember",
    dependencies=[Depends(require_permission("corebase.helpdesk.team.write"))],
)
async def deactivate_team_member(
    id: UUID,
    user_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> TeamMemberResponse:
    """Deactivate team member under row lock (DEF-06)."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskTeamService(session)
            member = await service.deactivate_member(
                tenant_id=ctx.tenant_id,
                team_id=id,
                user_id=user_id,
                actor=_actor(ctx),
            )
            return TeamMemberResponse(
                id=member.id,
                team_id=member.team_id,
                user_id=member.user_id,
                is_active=member.is_active,
                deactivated_at=member.deactivated_at,
                created_at=member.created_at,
                updated_at=member.updated_at,
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


# ==============================================================================
# SLA Policy Endpoints (16-17)
# ==============================================================================


@router_helpdesk.post(
    "/sla-policies",
    response_model=SlaPolicyResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createSlaPolicy",
    dependencies=[Depends(require_permission("corebase.helpdesk.sla.write"))],
)
async def create_sla_policy(
    body: SlaPolicyCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> SlaPolicyResponse:
    """Create an SLA policy with 4 priority rules."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = HelpdeskSlaService(session)
            policy = await service.create_sla_policy(
                tenant_id=ctx.tenant_id,
                body=body,
                actor=_actor(ctx),
            )
            _, rules = await service.get_sla_policy(tenant_id=ctx.tenant_id, policy_id=policy.id)
            return SlaPolicyResponse(
                id=policy.id,
                company_id=policy.company_id,
                name=policy.name,
                description=policy.description,
                is_default=policy.is_default,
                is_active=policy.is_active,
                created_at=policy.created_at,
                updated_at=policy.updated_at,
                rules=[
                    SlaRuleResponse(
                        id=r.id,
                        priority=r.priority,
                        first_response_target_seconds=r.first_response_target_seconds,
                        resolution_target_seconds=r.resolution_target_seconds,
                        created_at=r.created_at,
                        updated_at=r.updated_at,
                    )
                    for r in rules
                ],
            )
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


@router_helpdesk.get(
    "/sla-policies",
    response_model=list[SlaPolicyResponse],
    operation_id="listSlaPolicies",
    dependencies=[Depends(require_permission("corebase.helpdesk.ticket.read"))],
)
async def list_sla_policies(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    company_id: Annotated[UUID, Query()],
    page: Annotated[Page, Depends(Page)],
    is_active: Annotated[bool | None, Query()] = None,
) -> list[SlaPolicyResponse]:
    """List SLA policies for a company."""
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = HelpdeskSlaService(session)
            items = await service.list_sla_policies(
                tenant_id=ctx.tenant_id,
                company_id=company_id,
                is_active=is_active,
                limit=page.limit,
                offset=page.offset,
            )
            return [
                SlaPolicyResponse(
                    id=p.id,
                    company_id=p.company_id,
                    name=p.name,
                    description=p.description,
                    is_default=p.is_default,
                    is_active=p.is_active,
                    created_at=p.created_at,
                    updated_at=p.updated_at,
                    rules=[
                        SlaRuleResponse(
                            id=r.id,
                            priority=r.priority,
                            first_response_target_seconds=r.first_response_target_seconds,
                            resolution_target_seconds=r.resolution_target_seconds,
                            created_at=r.created_at,
                            updated_at=r.updated_at,
                        )
                        for r in rules
                    ],
                )
                for p, rules in items
            ]
    except Exception as exc:
        raise map_helpdesk_error(exc) from exc


__all__ = ["HELPDESK_PREFIX", "router_helpdesk"]
