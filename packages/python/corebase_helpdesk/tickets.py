"""HelpdeskTicketService business operations."""

import hashlib
import json
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_business_foundation import NumberingService, NumberSeriesError, Party
from corebase_contracts import Actor
from corebase_core import AuditService, Company, User

from .errors import (
    CompanyMismatchError,
    IdempotencyPayloadMismatchError,
    IllegalStateTransitionError,
    InactivePartyError,
    InvalidMessageDirectionError,
    MissingCancelReasonError,
    MissingIdempotencyKeyError,
    MissingResolutionSummaryError,
    NumberSeriesInactiveError,
    PartyNotFoundError,
    SlaPolicyNotFoundError,
    TeamNotFoundError,
    TicketNotFoundError,
    TicketTerminalStateError,
    UserNotFoundError,
)
from .events import (
    emit_ticket_assigned,
    emit_ticket_created,
    emit_ticket_message_posted,
    emit_ticket_reopened,
    emit_ticket_status_changed,
)
from .models import (
    HelpdeskSlaPolicy,
    HelpdeskSlaRule,
    HelpdeskTeam,
    HelpdeskTicket,
    HelpdeskTicketMessage,
    HelpdeskTicketResolutionCycle,
)
from .schemas import (
    TicketAssignBody,
    TicketCreateBody,
    TicketMessageCreateBody,
    TicketTransitionBody,
    TicketUpdateBody,
)
from .service_rules import (
    LEGAL_TRANSITIONS,
    TERMINAL_STATUSES,
    _utcnow,
    validate_transition,
)


class HelpdeskTicketService:
    """Domain service managing ticket aggregates, FSM, cycles, messages, and idempotency."""

    LEGAL_TRANSITIONS = LEGAL_TRANSITIONS

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @classmethod
    def validate_transition(cls, from_status: str, to_status: str) -> None:
        """Validate that transition is legal (Specification V9 §12.2)."""
        validate_transition(from_status, to_status)

    @classmethod
    def validate_reopen(
        cls, from_status: str, reason: str = "Reopen", ticket_id: UUID | None = None
    ) -> None:
        """Validate that ticket can be reopened (Specification V9 §12.2, DEF-10)."""
        if from_status != "resolved":
            target = f"Ticket {ticket_id} " if ticket_id else "Ticket "
            raise IllegalStateTransitionError(
                f"{target}cannot be reopened from status '{from_status}' (must be 'resolved')"
            )
        if not reason or not reason.strip():
            raise IllegalStateTransitionError("Reopening a ticket requires a non-empty reason")

    @staticmethod
    def hash_request_body(body: TicketCreateBody) -> str:
        """Deterministic request hashing using JSON-mode Pydantic serialization (DEF-05)."""
        payload = body.model_dump(mode="json")
        canonical_bytes = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(canonical_bytes).hexdigest()

    async def create_ticket(
        self,
        *,
        tenant_id: UUID,
        user_id: UUID,
        actor: Actor,
        idempotency_key: str | None,
        body: TicketCreateBody,
    ) -> tuple[HelpdeskTicket, int]:
        """Create ticket with durable idempotency (DEF-01, DEF-05, DEF-07).

        Returns (ticket, status_code) where status_code is 201 Created or 200 OK replay.
        """
        # 1. Validate idempotency key presence
        if not idempotency_key or not idempotency_key.strip():
            raise MissingIdempotencyKeyError("Idempotency-Key header is required")
        clean_key = idempotency_key.strip()
        if len(clean_key) > 128:
            raise MissingIdempotencyKeyError("Idempotency-Key exceeds 128 characters")

        # 2. Validate company exists in tenant
        company = (
            await self._session.execute(
                select(Company).where(Company.id == body.company_id, Company.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()
        if company is None:
            raise CompanyMismatchError(f"Company {body.company_id} not found in tenant")

        # 3. Validate customer_party_id
        customer = (
            await self._session.execute(
                select(Party).where(
                    Party.id == body.customer_party_id, Party.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if customer is None:
            raise PartyNotFoundError(f"Customer party {body.customer_party_id} not found")
        if customer.deactivated_at is not None:
            raise InactivePartyError(f"Customer party {body.customer_party_id} is inactive")

        # 4. Validate contact_party_id if provided
        if body.contact_party_id is not None:
            contact = (
                await self._session.execute(
                    select(Party).where(
                        Party.id == body.contact_party_id, Party.tenant_id == tenant_id
                    )
                )
            ).scalar_one_or_none()
            if contact is None:
                raise PartyNotFoundError(f"Contact party {body.contact_party_id} not found")
            if contact.deactivated_at is not None:
                raise InactivePartyError(f"Contact party {body.contact_party_id} is inactive")

        # 5. Validate assigned_team_id if provided
        if body.assigned_team_id is not None:
            team = (
                await self._session.execute(
                    select(HelpdeskTeam).where(
                        HelpdeskTeam.id == body.assigned_team_id,
                        HelpdeskTeam.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if team is None:
                raise TeamNotFoundError(f"Assigned team {body.assigned_team_id} not found")
            if team.company_id != body.company_id:
                raise CompanyMismatchError(
                    f"Assigned team {body.assigned_team_id} belongs to different company"
                )

        # 6. Validate assigned_user_id if provided
        if body.assigned_user_id is not None:
            u = (
                await self._session.execute(
                    select(User).where(
                        User.id == body.assigned_user_id, User.tenant_id == tenant_id
                    )
                )
            ).scalar_one_or_none()
            if u is None:
                raise UserNotFoundError(f"Assigned user {body.assigned_user_id} not found")
            if u.disabled_at is not None:
                raise UserNotFoundError(f"Assigned user {body.assigned_user_id} is disabled")

        # 7. Resolve effective SLA policy
        effective_sla_policy_id = body.sla_policy_id
        if effective_sla_policy_id is not None:
            pol = (
                await self._session.execute(
                    select(HelpdeskSlaPolicy).where(
                        HelpdeskSlaPolicy.id == effective_sla_policy_id,
                        HelpdeskSlaPolicy.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if pol is None:
                raise SlaPolicyNotFoundError(f"SLA policy {effective_sla_policy_id} not found")
            if pol.company_id != body.company_id:
                raise CompanyMismatchError(
                    f"SLA policy {effective_sla_policy_id} belongs to different company"
                )
        else:
            # Check for active default policy for company
            default_pol = (
                await self._session.execute(
                    select(HelpdeskSlaPolicy).where(
                        HelpdeskSlaPolicy.tenant_id == tenant_id,
                        HelpdeskSlaPolicy.company_id == body.company_id,
                        HelpdeskSlaPolicy.is_default.is_(True),
                        HelpdeskSlaPolicy.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if default_pol is not None:
                effective_sla_policy_id = default_pol.id

        # 8. Compute request hash & tentative ticket id
        request_hash = self.hash_request_body(body)
        tentative_ticket_id = uuid4()
        now = _utcnow()

        # 9. Attempt idempotency reservation
        reserve_sql = text(
            """
            INSERT INTO helpdesk_ticket_idempotency (
                id, tenant_id, user_id, idempotency_key, request_hash, ticket_id, created_at
            ) VALUES (
                gen_random_uuid(), :tid, :uid, :key, :hash, :tentative_id, clock_timestamp()
            )
            ON CONFLICT ON CONSTRAINT uq_helpdesk_ticket_idempotency_user_key
            DO NOTHING
            RETURNING ticket_id, request_hash;
            """
        )
        res_row = (
            await self._session.execute(
                reserve_sql,
                {
                    "tid": str(tenant_id),
                    "uid": str(user_id),
                    "key": clean_key,
                    "hash": request_hash,
                    "tentative_id": str(tentative_ticket_id),
                },
            )
        ).first()

        # EVALUATE RESERVATION
        if res_row is not None:
            # CASE A: WINNER FLOW (Row returned)
            # a. Ensure NumberSeries and allocate ticket number (DEF-07)
            numbering = NumberingService(self._session)
            await numbering.ensure_series(
                tenant_id=tenant_id,
                company_id=body.company_id,
                doc_type="ticket",
                prefix="TICK",  # DEF-07: prefix without trailing hyphen
            )
            try:
                _, ticket_number = await numbering.allocate(
                    tenant_id=tenant_id,
                    company_id=body.company_id,
                    doc_type="ticket",
                    width=8,
                )
            except NumberSeriesError as exc:
                raise NumberSeriesInactiveError(
                    f"NumberSeries for ticket is inactive or unavailable: {exc}"
                ) from exc

            # b. Calculate SLA targets snapshot (DEF-02)
            first_response_target_seconds: int | None = None
            first_response_due_at: datetime | None = None
            resolution_target_seconds: int | None = None
            base_due_at: datetime | None = None

            if effective_sla_policy_id is not None:
                rule = (
                    await self._session.execute(
                        select(HelpdeskSlaRule).where(
                            HelpdeskSlaRule.tenant_id == tenant_id,
                            HelpdeskSlaRule.sla_policy_id == effective_sla_policy_id,
                            HelpdeskSlaRule.priority == body.priority,
                        )
                    )
                ).scalar_one_or_none()
                if rule is not None:
                    first_response_target_seconds = rule.first_response_target_seconds
                    first_response_due_at = now + timedelta(seconds=first_response_target_seconds)
                    resolution_target_seconds = rule.resolution_target_seconds
                    base_due_at = now + timedelta(seconds=resolution_target_seconds)

            current_due_at = base_due_at

            # c. Insert helpdesk_tickets row
            ticket = HelpdeskTicket(
                id=tentative_ticket_id,
                tenant_id=tenant_id,
                company_id=body.company_id,
                ticket_number=ticket_number,
                title=body.title,
                description=body.description,
                status="open",
                priority=body.priority,
                source_channel=body.source_channel,
                customer_party_id=body.customer_party_id,
                contact_party_id=body.contact_party_id,
                assigned_team_id=body.assigned_team_id,
                assigned_user_id=body.assigned_user_id,
                sla_policy_id=effective_sla_policy_id,
                first_response_target_seconds=first_response_target_seconds,
                first_response_due_at=first_response_due_at,
                first_responded_at=None,
                created_at=now,
                updated_at=now,
                closed_at=None,
                cancelled_at=None,
                last_reopened_at=None,
            )
            self._session.add(ticket)
            await self._session.flush()

            # d. Insert Cycle 1 into helpdesk_ticket_resolution_cycles
            cycle1 = HelpdeskTicketResolutionCycle(
                id=uuid4(),
                tenant_id=tenant_id,
                ticket_id=tentative_ticket_id,
                cycle_number=1,
                resolution_target_seconds=resolution_target_seconds,
                base_due_at=base_due_at,
                current_due_at=current_due_at,
                started_at=now,
                paused_at=None,
                accumulated_pause_seconds=0,
                resolved_at=None,
                resolution_summary=None,
                abandoned_at=None,
                abandon_reason=None,
                created_at=now,
                updated_at=now,
            )
            self._session.add(cycle1)
            await self._session.flush()

            # e. Audit log
            audit = AuditService(self._session)
            await audit.record(
                tenant_id=tenant_id,
                actor_type=actor.type,
                actor_id=actor.id,
                action="helpdesk.ticket.created",
                resource_type="ticket",
                resource_id=str(tentative_ticket_id),
                context={"ticket_number": ticket_number, "company_id": str(body.company_id)},
            )

            # f. Outbox event
            await emit_ticket_created(
                self._session,
                tenant_id=tenant_id,
                company_id=body.company_id,
                actor=actor,
                ticket_id=tentative_ticket_id,
                ticket_number=ticket_number,
                customer_party_id=body.customer_party_id,
            )

            return ticket, 201

        # CASE B: LOSER FLOW (Conflict detected)
        read_sql = text(
            """
            SELECT ticket_id, request_hash FROM helpdesk_ticket_idempotency
            WHERE tenant_id = :tid AND user_id = :uid AND idempotency_key = :key;
            """
        )
        winning_row = (
            await self._session.execute(
                read_sql,
                {"tid": str(tenant_id), "uid": str(user_id), "key": clean_key},
            )
        ).first()

        if winning_row is None:  # pragma: no cover - concurrent winner rolled back
            # Retry create
            return await self.create_ticket(
                tenant_id=tenant_id,
                user_id=user_id,
                actor=actor,
                idempotency_key=idempotency_key,
                body=body,
            )

        winning_ticket_id = UUID(str(winning_row[0]))
        winning_hash = str(winning_row[1])

        if winning_hash == request_hash:
            # Replay detected — fetch winning ticket and return 200 OK replay
            ticket = (
                await self._session.execute(
                    select(HelpdeskTicket).where(
                        HelpdeskTicket.id == winning_ticket_id,
                        HelpdeskTicket.tenant_id == tenant_id,
                    )
                )
            ).scalar_one()
            return ticket, 200

        # Hash mismatch -> HTTP 409 Conflict
        raise IdempotencyPayloadMismatchError(
            f"Idempotency key '{clean_key}' was previously used with a different request payload"
        )

    async def get_ticket(self, *, tenant_id: UUID, ticket_id: UUID) -> HelpdeskTicket:
        """Fetch ticket by ID within tenant."""
        ticket = (
            await self._session.execute(
                select(HelpdeskTicket).where(
                    HelpdeskTicket.id == ticket_id, HelpdeskTicket.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if ticket is None:
            raise TicketNotFoundError(f"Ticket {ticket_id} not found")
        return ticket

    async def list_tickets(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID | None = None,
        status: str | None = None,
        priority: str | None = None,
        assigned_user_id: UUID | None = None,
        assigned_team_id: UUID | None = None,
        customer_party_id: UUID | None = None,
        q: str = "",
        unassigned: bool = False,
        newest: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> list[HelpdeskTicket]:
        """List tickets with optional company and other filters."""
        stmt = (
            select(HelpdeskTicket)
            .where(
                HelpdeskTicket.tenant_id == tenant_id,
            )
            .order_by(
                *(
                    (HelpdeskTicket.created_at.desc(), HelpdeskTicket.id.desc())
                    if newest
                    else (HelpdeskTicket.created_at.asc(), HelpdeskTicket.id.asc())
                )
            )
            .limit(limit)
            .offset(offset)
        )
        if company_id is not None:
            stmt = stmt.where(HelpdeskTicket.company_id == company_id)
        if customer_party_id is not None:
            stmt = stmt.where(HelpdeskTicket.customer_party_id == customer_party_id)
        if q:
            stmt = stmt.where(
                or_(
                    func.strpos(func.lower(HelpdeskTicket.title), q.lower()) > 0,
                    func.strpos(func.lower(HelpdeskTicket.description), q.lower()) > 0,
                    func.strpos(func.lower(HelpdeskTicket.ticket_number), q.lower()) > 0,
                )
            )
        if unassigned:
            stmt = stmt.where(
                HelpdeskTicket.assigned_user_id.is_(None), HelpdeskTicket.assigned_team_id.is_(None)
            )
        if status is not None:
            stmt = stmt.where(HelpdeskTicket.status == status)
        if priority is not None:
            stmt = stmt.where(HelpdeskTicket.priority == priority)
        if assigned_user_id is not None:
            stmt = stmt.where(HelpdeskTicket.assigned_user_id == assigned_user_id)
        if assigned_team_id is not None:
            stmt = stmt.where(HelpdeskTicket.assigned_team_id == assigned_team_id)

        return list((await self._session.execute(stmt)).scalars().all())

    async def update_ticket_metadata(
        self,
        *,
        tenant_id: UUID,
        ticket_id: UUID,
        body: TicketUpdateBody,
        actor: Actor,
    ) -> HelpdeskTicket:
        """Update ticket metadata (DEF-02: priority changes do NOT recalculate SLA)."""
        ticket = (
            await self._session.execute(
                select(HelpdeskTicket)
                .where(HelpdeskTicket.id == ticket_id, HelpdeskTicket.tenant_id == tenant_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if ticket is None:
            raise TicketNotFoundError(f"Ticket {ticket_id} not found")

        if ticket.status in TERMINAL_STATUSES or ticket.status == "resolved":
            raise TicketTerminalStateError(
                f"Ticket {ticket_id} is in status '{ticket.status}' and cannot be mutated"
            )

        if body.contact_party_id is not None:
            contact = (
                await self._session.execute(
                    select(Party).where(
                        Party.id == body.contact_party_id, Party.tenant_id == tenant_id
                    )
                )
            ).scalar_one_or_none()
            if contact is None:
                raise PartyNotFoundError(f"Contact party {body.contact_party_id} not found")
            if contact.deactivated_at is not None:
                raise InactivePartyError(f"Contact party {body.contact_party_id} is inactive")
            ticket.contact_party_id = body.contact_party_id

        if body.title is not None:
            ticket.title = body.title
        if body.description is not None:
            ticket.description = body.description
        if body.priority is not None:
            # DEF-02: updates display priority ONLY; SLA targets are strictly snapshotted
            ticket.priority = body.priority

        ticket.updated_at = _utcnow()
        await self._session.flush()

        audit = AuditService(self._session)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor.type,
            actor_id=actor.id,
            action="helpdesk.ticket.updated",
            resource_type="ticket",
            resource_id=str(ticket.id),
            context={"priority": ticket.priority},
        )

        return ticket

    async def assign_ticket(
        self,
        *,
        tenant_id: UUID,
        ticket_id: UUID,
        body: TicketAssignBody,
        actor: Actor,
    ) -> HelpdeskTicket:
        """Assign ticket to a team and/or user."""
        ticket = (
            await self._session.execute(
                select(HelpdeskTicket)
                .where(HelpdeskTicket.id == ticket_id, HelpdeskTicket.tenant_id == tenant_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if ticket is None:
            raise TicketNotFoundError(f"Ticket {ticket_id} not found")

        if ticket.status in TERMINAL_STATUSES or ticket.status == "resolved":
            raise TicketTerminalStateError(
                f"Ticket {ticket_id} is in status '{ticket.status}' and cannot be assigned"
            )

        # Validate team if supplied
        if body.assigned_team_id is not None:
            team = (
                await self._session.execute(
                    select(HelpdeskTeam).where(
                        HelpdeskTeam.id == body.assigned_team_id,
                        HelpdeskTeam.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if team is None:
                raise TeamNotFoundError(f"Team {body.assigned_team_id} not found")
            if team.company_id != ticket.company_id:
                raise CompanyMismatchError(
                    f"Team {body.assigned_team_id} belongs to different company"
                )

        # Validate user if supplied
        if body.assigned_user_id is not None:
            u = (
                await self._session.execute(
                    select(User).where(
                        User.id == body.assigned_user_id, User.tenant_id == tenant_id
                    )
                )
            ).scalar_one_or_none()
            if u is None:
                raise UserNotFoundError(f"User {body.assigned_user_id} not found")
            if u.disabled_at is not None:
                raise UserNotFoundError(f"User {body.assigned_user_id} is disabled")

        ticket.assigned_team_id = body.assigned_team_id
        ticket.assigned_user_id = body.assigned_user_id
        ticket.updated_at = _utcnow()
        await self._session.flush()

        audit = AuditService(self._session)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor.type,
            actor_id=actor.id,
            action="helpdesk.ticket.assigned",
            resource_type="ticket",
            resource_id=str(ticket.id),
            context={
                "assigned_team_id": str(ticket.assigned_team_id)
                if ticket.assigned_team_id
                else None,
                "assigned_user_id": str(ticket.assigned_user_id)
                if ticket.assigned_user_id
                else None,
            },
        )

        await emit_ticket_assigned(
            self._session,
            tenant_id=tenant_id,
            company_id=ticket.company_id,
            actor=actor,
            ticket_id=ticket.id,
            assigned_team_id=ticket.assigned_team_id,
            assigned_user_id=ticket.assigned_user_id,
        )

        return ticket

    async def transition_ticket(
        self,
        *,
        tenant_id: UUID,
        ticket_id: UUID,
        body: TicketTransitionBody,
        actor: Actor,
    ) -> HelpdeskTicket:
        """Execute one of the legal FSM transitions (Specification V9 §12.2)."""
        ticket = (
            await self._session.execute(
                select(HelpdeskTicket)
                .where(HelpdeskTicket.id == ticket_id, HelpdeskTicket.tenant_id == tenant_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if ticket is None:
            raise TicketNotFoundError(f"Ticket {ticket_id} not found")

        from_status = ticket.status
        to_status = body.to_status

        # Active resolution cycle for ticket
        active_cycle = (
            await self._session.execute(
                select(HelpdeskTicketResolutionCycle)
                .where(
                    HelpdeskTicketResolutionCycle.ticket_id == ticket_id,
                    HelpdeskTicketResolutionCycle.tenant_id == tenant_id,
                    HelpdeskTicketResolutionCycle.resolved_at.is_(None),
                    HelpdeskTicketResolutionCycle.abandoned_at.is_(None),
                )
                .with_for_update()
            )
        ).scalar_one_or_none()

        now = _utcnow()

        # Validate legal transitions (Specification V9 §12.2)
        self.validate_transition(from_status, to_status)

        # Transition 1: start (open -> in_progress)
        if from_status == "open" and to_status == "in_progress":
            ticket.status = "in_progress"
            ticket.updated_at = now

        # Transition 2: pause (in_progress -> pending_requester)
        elif from_status == "in_progress" and to_status == "pending_requester":
            ticket.status = "pending_requester"
            ticket.updated_at = now
            if active_cycle is not None:
                active_cycle.paused_at = now
                active_cycle.updated_at = now

        # Transition 3: resume (pending_requester -> in_progress)
        elif from_status == "pending_requester" and to_status == "in_progress":
            ticket.status = "in_progress"
            ticket.updated_at = now
            if active_cycle is not None:
                if active_cycle.paused_at is not None:
                    pause_secs = int((now - active_cycle.paused_at).total_seconds())
                    active_cycle.accumulated_pause_seconds += max(0, pause_secs)
                    if active_cycle.base_due_at is not None:
                        active_cycle.current_due_at = active_cycle.base_due_at + timedelta(
                            seconds=active_cycle.accumulated_pause_seconds
                        )
                    active_cycle.paused_at = None
                active_cycle.updated_at = now

        # Transition 4 & 5: resolve_direct (open -> resolved) or resolve (in_progress -> resolved)
        elif from_status in ("open", "in_progress") and to_status == "resolved":
            if not body.resolution_summary or not body.resolution_summary.strip():
                raise MissingResolutionSummaryError(
                    "Transition to resolved requires a non-empty resolution_summary"
                )
            ticket.status = "resolved"
            ticket.updated_at = now
            if active_cycle is not None:
                active_cycle.resolved_at = now
                active_cycle.resolution_summary = body.resolution_summary.strip()
                active_cycle.updated_at = now

        # Transition 6: close_direct (open -> closed)
        elif from_status == "open" and to_status == "closed":
            ticket.status = "closed"
            ticket.closed_at = now
            ticket.updated_at = now
            if active_cycle is not None:
                active_cycle.abandoned_at = now
                active_cycle.abandon_reason = "Closed directly"
                active_cycle.updated_at = now

        # Transition 7: close (resolved -> closed)
        elif from_status == "resolved" and to_status == "closed":
            ticket.status = "closed"
            ticket.closed_at = now
            ticket.updated_at = now

        # Transition 8 & 9: cancel (open, in_progress, pending_requester -> cancelled)
        elif (
            from_status in ("open", "in_progress", "pending_requester") and to_status == "cancelled"
        ):
            cancel_reason = (body.cancel_reason or "").strip()
            if not cancel_reason:
                raise MissingCancelReasonError(
                    "Transition to cancelled requires a non-empty cancel_reason"
                )
            ticket.status = "cancelled"
            ticket.cancelled_at = now
            ticket.updated_at = now
            if active_cycle is not None:
                active_cycle.abandoned_at = now
                active_cycle.abandon_reason = cancel_reason
                active_cycle.updated_at = now

        else:
            raise IllegalStateTransitionError(
                f"Transition from '{from_status}' to '{to_status}' is illegal"
            )

        await self._session.flush()

        cycle_num = active_cycle.cycle_number if active_cycle is not None else 1

        audit = AuditService(self._session)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor.type,
            actor_id=actor.id,
            action="helpdesk.ticket.transitioned",
            resource_type="ticket",
            resource_id=str(ticket.id),
            context={"from_status": from_status, "to_status": to_status},
        )

        await emit_ticket_status_changed(
            self._session,
            tenant_id=tenant_id,
            company_id=ticket.company_id,
            actor=actor,
            ticket_id=ticket.id,
            from_status=from_status,
            to_status=to_status,
            cycle_number=cycle_num,
        )

        return ticket

    async def reopen_ticket(
        self,
        *,
        tenant_id: UUID,
        ticket_id: UUID,
        reason: str,
        actor: Actor,
    ) -> tuple[HelpdeskTicket, HelpdeskTicketResolutionCycle]:
        """Reopen a resolved ticket and create Cycle N+1 (Specification V9 §15.5, DEF-10)."""
        ticket = (
            await self._session.execute(
                select(HelpdeskTicket)
                .where(HelpdeskTicket.id == ticket_id, HelpdeskTicket.tenant_id == tenant_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if ticket is None:
            raise TicketNotFoundError(f"Ticket {ticket_id} not found")

        self.validate_reopen(ticket.status, reason, ticket_id=ticket.id)

        now = _utcnow()
        ticket.status = "in_progress"
        ticket.last_reopened_at = now
        ticket.updated_at = now

        # Get count of existing cycles to determine new cycle number
        count_cycles = (
            await self._session.execute(
                select(func.count(HelpdeskTicketResolutionCycle.id)).where(
                    HelpdeskTicketResolutionCycle.ticket_id == ticket_id,
                    HelpdeskTicketResolutionCycle.tenant_id == tenant_id,
                )
            )
        ).scalar_one()
        new_cycle_number = count_cycles + 1

        # Cycle 1 resolution target snapshot
        cycle1 = (
            await self._session.execute(
                select(HelpdeskTicketResolutionCycle).where(
                    HelpdeskTicketResolutionCycle.ticket_id == ticket_id,
                    HelpdeskTicketResolutionCycle.tenant_id == tenant_id,
                    HelpdeskTicketResolutionCycle.cycle_number == 1,
                )
            )
        ).scalar_one_or_none()

        original_target = cycle1.resolution_target_seconds if cycle1 is not None else None

        # Baseline formula (DEF-10)
        base_due_at: datetime | None = None
        current_due_at: datetime | None = None
        if original_target is not None:
            base_due_at = now + timedelta(seconds=original_target)
            current_due_at = base_due_at

        new_cycle = HelpdeskTicketResolutionCycle(
            id=uuid4(),
            tenant_id=tenant_id,
            ticket_id=ticket_id,
            cycle_number=new_cycle_number,
            resolution_target_seconds=original_target,
            base_due_at=base_due_at,
            current_due_at=current_due_at,
            started_at=now,
            paused_at=None,
            accumulated_pause_seconds=0,
            resolved_at=None,
            resolution_summary=None,
            abandoned_at=None,
            abandon_reason=None,
            created_at=now,
            updated_at=now,
        )
        self._session.add(new_cycle)
        await self._session.flush()

        audit = AuditService(self._session)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor.type,
            actor_id=actor.id,
            action="helpdesk.ticket.reopened",
            resource_type="ticket",
            resource_id=str(ticket.id),
            context={"reason": reason.strip(), "new_cycle_number": new_cycle_number},
        )

        await emit_ticket_reopened(
            self._session,
            tenant_id=tenant_id,
            company_id=ticket.company_id,
            actor=actor,
            ticket_id=ticket.id,
            reopened_by_user_id=UUID(actor.id),
            new_cycle_number=new_cycle_number,
            reason=reason.strip(),
        )

        return ticket, new_cycle

    async def list_resolution_cycles(
        self, *, tenant_id: UUID, ticket_id: UUID
    ) -> list[HelpdeskTicketResolutionCycle]:
        """List all resolution cycles for a ticket."""
        await self.get_ticket(tenant_id=tenant_id, ticket_id=ticket_id)
        stmt = (
            select(HelpdeskTicketResolutionCycle)
            .where(
                HelpdeskTicketResolutionCycle.ticket_id == ticket_id,
                HelpdeskTicketResolutionCycle.tenant_id == tenant_id,
            )
            .order_by(HelpdeskTicketResolutionCycle.cycle_number.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def post_message(
        self,
        *,
        tenant_id: UUID,
        ticket_id: UUID,
        body: TicketMessageCreateBody,
        recorded_by_user_id: UUID,
        actor: Actor,
    ) -> HelpdeskTicketMessage:
        """Post a threaded message or internal note to a ticket."""
        ticket = (
            await self._session.execute(
                select(HelpdeskTicket)
                .where(HelpdeskTicket.id == ticket_id, HelpdeskTicket.tenant_id == tenant_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if ticket is None:
            raise TicketNotFoundError(f"Ticket {ticket_id} not found")

        if ticket.status in TERMINAL_STATUSES or ticket.status == "resolved":
            raise TicketTerminalStateError(
                f"Ticket {ticket_id} is in status '{ticket.status}' and cannot receive messages"
            )

        # Direction invariants validation
        if body.message_type == "agent-reply":
            if body.sender_party_id is not None:
                raise InvalidMessageDirectionError("sender_party_id must be null for agent-reply")
        elif body.message_type == "requester-message":
            if body.sender_party_id is None:
                raise InvalidMessageDirectionError(
                    "sender_party_id is required for requester-message"
                )
            party = (
                await self._session.execute(
                    select(Party).where(
                        Party.id == body.sender_party_id, Party.tenant_id == tenant_id
                    )
                )
            ).scalar_one_or_none()
            if party is None:
                raise PartyNotFoundError(f"Sender party {body.sender_party_id} not found")
            if party.deactivated_at is not None:
                raise InactivePartyError(f"Sender party {body.sender_party_id} is inactive")
        elif body.message_type == "internal-note" and body.sender_party_id is not None:
            raise InvalidMessageDirectionError("sender_party_id must be null for internal-note")

        now = _utcnow()

        # First-response SLA satisfied exclusively by agent-reply (§15.3, §22 of prompt)
        if body.message_type == "agent-reply" and ticket.first_responded_at is None:
            ticket.first_responded_at = now
            ticket.updated_at = now

        msg = HelpdeskTicketMessage(
            id=uuid4(),
            tenant_id=tenant_id,
            ticket_id=ticket_id,
            message_type=body.message_type,
            recorded_by_user_id=recorded_by_user_id,
            sender_party_id=body.sender_party_id,
            body=body.body,
            created_at=now,
        )
        self._session.add(msg)
        await self._session.flush()

        audit = AuditService(self._session)
        # Note: body is NEVER included in audit context (confidentiality invariant)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor.type,
            actor_id=actor.id,
            action="helpdesk.ticket.message_posted",
            resource_type="ticket_message",
            resource_id=str(msg.id),
            context={"ticket_id": str(ticket_id), "message_type": body.message_type},
        )

        # Outbox event: emitted ONLY for public messages; internal-note emits NONE (§16.2)
        await emit_ticket_message_posted(
            self._session,
            tenant_id=tenant_id,
            company_id=ticket.company_id,
            actor=actor,
            ticket_id=ticket_id,
            message_id=msg.id,
            message_type=body.message_type,
            recorded_by_user_id=recorded_by_user_id,
            sender_party_id=body.sender_party_id,
        )

        return msg

    async def list_messages(
        self,
        *,
        tenant_id: UUID,
        ticket_id: UUID,
        can_read_notes: bool,
    ) -> list[HelpdeskTicketMessage]:
        """List messages for a ticket. Internal notes are filtered if can_read_notes is False."""
        await self.get_ticket(tenant_id=tenant_id, ticket_id=ticket_id)
        stmt = (
            select(HelpdeskTicketMessage)
            .where(
                HelpdeskTicketMessage.ticket_id == ticket_id,
                HelpdeskTicketMessage.tenant_id == tenant_id,
            )
            .order_by(HelpdeskTicketMessage.created_at.asc())
        )
        if not can_read_notes:
            stmt = stmt.where(HelpdeskTicketMessage.message_type != "internal-note")

        return list((await self._session.execute(stmt)).scalars().all())
