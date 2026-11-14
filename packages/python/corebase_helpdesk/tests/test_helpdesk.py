"""Phase 7: Helpdesk / Service Management v1 — Unit & Contract Tests.

Pure-Python contract proofs:
- Manifest validation (10 permissions, 5 events, Business Module tier);
- Pydantic schema validation with extra="forbid" on all 10 request models;
- Request hashing canonicalization discipline;
- FSM transition matrix (exactly 10 legal transitions, no 'reopened' state);
- Message invariants and direction rules;
- OpenAPI endpoint registry (exactly 17 endpoints with required operationIds).
"""

from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from pydantic import BaseModel, ValidationError

from corebase_helpdesk import (
    HELPDESK_EVENTS,
    HELPDESK_MANIFEST,
    HELPDESK_MODULE_NAME,
    HELPDESK_PERMISSIONS,
    router_helpdesk,
)
from corebase_helpdesk.errors import IllegalStateTransitionError
from corebase_helpdesk.schemas import (
    SlaPolicyCreateBody,
    SlaRuleCreateBody,
    TeamCreateBody,
    TeamMemberAddBody,
    TicketAssignBody,
    TicketCreateBody,
    TicketCreateResult,
    TicketMessageCreateBody,
    TicketReopenBody,
    TicketTransitionBody,
    TicketUpdateBody,
)
from corebase_helpdesk.services import VALID_STATUSES, HelpdeskTicketService
from corebase_manifest import is_tier_dependency_allowed, validate_manifest


class TestHelpdeskManifest:
    def test_manifest_is_valid_against_registry(self):
        result = validate_manifest(HELPDESK_MANIFEST)
        assert result.valid, [issue.code for issue in result.issues]
        assert result.manifest is not None
        assert result.manifest.name == HELPDESK_MODULE_NAME
        assert result.manifest.tier == "business-module"

    def test_tier_dependency_direction(self):
        assert is_tier_dependency_allowed("business-module", "business-foundation")
        assert not is_tier_dependency_allowed("business-foundation", "business-module")
        assert not is_tier_dependency_allowed("platform-core", "business-module")

    def test_all_declared_events_match_vocabulary(self):
        manifest_events = set(HELPDESK_MANIFEST["contributes"]["events"]["emits"])
        assert manifest_events == set(HELPDESK_EVENTS)
        assert len(manifest_events) == 5
        assert manifest_events == {
            "helpdesk.ticket.created",
            "helpdesk.ticket.assigned",
            "helpdesk.ticket.status-changed",
            "helpdesk.ticket.reopened",
            "helpdesk.ticket.message-posted",
        }

    def test_all_declared_permissions_are_namespaced(self):
        manifest_perms = {p["key"] for p in HELPDESK_PERMISSIONS}
        assert len(manifest_perms) == 10
        for perm in manifest_perms:
            assert perm.startswith("corebase.helpdesk.")
        assert manifest_perms == {
            "corebase.helpdesk.ticket.read",
            "corebase.helpdesk.ticket.write",
            "corebase.helpdesk.ticket.admin",
            "corebase.helpdesk.assignment.write",
            "corebase.helpdesk.transition.write",
            "corebase.helpdesk.message.write",
            "corebase.helpdesk.note.read",
            "corebase.helpdesk.note.write",
            "corebase.helpdesk.team.write",
            "corebase.helpdesk.sla.write",
        }


class TestHelpdeskSchemas:
    def test_all_10_request_models_forbid_extra_fields(self):
        cid = uuid4()
        uid = uuid4()
        pid = uuid4()
        models: list[tuple[type[BaseModel], dict[str, Any]]] = [
            (
                TicketCreateBody,
                {
                    "company_id": cid,
                    "title": "Issue",
                    "description": "Details",
                    "customer_party_id": pid,
                    "extra_field": "disallowed",
                },
            ),
            (
                TicketUpdateBody,
                {
                    "title": "New Title",
                    "extra_field": "disallowed",
                },
            ),
            (
                TicketAssignBody,
                {
                    "assigned_team_id": cid,
                    "extra_field": "disallowed",
                },
            ),
            (
                TicketTransitionBody,
                {
                    "to_status": "in_progress",
                    "extra_field": "disallowed",
                },
            ),
            (
                TicketReopenBody,
                {
                    "reason": "Reopened",
                    "extra_field": "disallowed",
                },
            ),
            (
                TicketMessageCreateBody,
                {
                    "message_type": "agent-reply",
                    "body": "Hello",
                    "extra_field": "disallowed",
                },
            ),
            (
                TeamCreateBody,
                {
                    "company_id": cid,
                    "name": "Support Tier 1",
                    "extra_field": "disallowed",
                },
            ),
            (
                TeamMemberAddBody,
                {
                    "user_id": uid,
                    "extra_field": "disallowed",
                },
            ),
            (
                SlaRuleCreateBody,
                {
                    "priority": "high",
                    "first_response_target_seconds": 3600,
                    "resolution_target_seconds": 14400,
                    "extra_field": "disallowed",
                },
            ),
            (
                SlaPolicyCreateBody,
                {
                    "company_id": cid,
                    "name": "Gold SLA",
                    "rules": [
                        {
                            "priority": "low",
                            "first_response_target_seconds": 14400,
                            "resolution_target_seconds": 86400,
                        },
                        {
                            "priority": "medium",
                            "first_response_target_seconds": 7200,
                            "resolution_target_seconds": 43200,
                        },
                        {
                            "priority": "high",
                            "first_response_target_seconds": 3600,
                            "resolution_target_seconds": 21600,
                        },
                        {
                            "priority": "urgent",
                            "first_response_target_seconds": 900,
                            "resolution_target_seconds": 7200,
                        },
                    ],
                    "extra_field": "disallowed",
                },
            ),
        ]
        assert len(models) == 10
        for model_cls, payload in models:
            with pytest.raises(ValidationError):
                model_cls(**payload)

    def test_ticket_create_validation(self):
        cid = uuid4()
        pid = uuid4()
        # Empty title rejected
        with pytest.raises(ValidationError):
            TicketCreateBody(
                company_id=cid,
                title="",
                description="desc",
                customer_party_id=pid,
            )
        # Empty description rejected
        with pytest.raises(ValidationError):
            TicketCreateBody(
                company_id=cid,
                title="title",
                description="",
                customer_party_id=pid,
            )
        # Invalid channel rejected
        with pytest.raises(ValidationError):
            TicketCreateBody(
                company_id=cid,
                title="title",
                description="desc",
                customer_party_id=pid,
                source_channel="sms",  # type: ignore[arg-type]
            )
        # Invalid priority rejected
        with pytest.raises(ValidationError):
            TicketCreateBody(
                company_id=cid,
                title="title",
                description="desc",
                customer_party_id=pid,
                priority="critical",  # type: ignore[arg-type]
            )

    def test_canonical_json_hashing(self):
        cid = uuid4()
        cust_id = uuid4()
        req1 = TicketCreateBody(
            company_id=cid,
            title="Printer issue",
            description="Broken printer",
            customer_party_id=cust_id,
            priority="urgent",
        )
        req2 = TicketCreateBody(
            company_id=cid,
            customer_party_id=cust_id,
            priority="urgent",
            description="Broken printer",
            title="Printer issue",
        )
        hash1 = HelpdeskTicketService.hash_request_body(req1)
        hash2 = HelpdeskTicketService.hash_request_body(req2)
        assert hash1 == hash2
        assert len(hash1) == 64
        assert all(c in "0123456789abcdef" for c in hash1)


class TestHelpdeskFsmRules:
    """Exhaustive FSM transition & reopen validation against production seam (Spec V9 §12.2)."""

    def test_production_legal_transitions_count_and_normative_set(self):
        """Production source of truth defines exactly 10 legal transitions."""
        assert len(HelpdeskTicketService.LEGAL_TRANSITIONS) == 10
        assert len(VALID_STATUSES) == 6
        expected_normative_transitions = {
            ("open", "in_progress"),
            ("in_progress", "pending_requester"),
            ("pending_requester", "in_progress"),
            ("open", "resolved"),
            ("in_progress", "resolved"),
            ("open", "closed"),
            ("resolved", "closed"),
            ("open", "cancelled"),
            ("in_progress", "cancelled"),
            ("pending_requester", "cancelled"),
        }
        assert expected_normative_transitions == HelpdeskTicketService.LEGAL_TRANSITIONS
        # Specifically verify: close_direct is legal, pending_requester -> resolved is illegal
        assert ("open", "closed") in HelpdeskTicketService.LEGAL_TRANSITIONS
        assert ("pending_requester", "resolved") not in HelpdeskTicketService.LEGAL_TRANSITIONS

    def test_all_36_state_pairs_exercise_production_validation(self):
        """Exhaustively verify all 36 (6x6) state pairs against production transition validation.

        Exactly 10 legal transitions are accepted.
        Exactly 26 illegal transitions are rejected with IllegalStateTransitionError.
        """
        accepted_count = 0
        rejected_count = 0

        for from_st in sorted(VALID_STATUSES):
            for to_st in sorted(VALID_STATUSES):
                if (from_st, to_st) in HelpdeskTicketService.LEGAL_TRANSITIONS:
                    # Production validation must accept legal transition
                    HelpdeskTicketService.validate_transition(from_st, to_st)
                    accepted_count += 1
                else:
                    # Production validation must raise IllegalStateTransitionError
                    with pytest.raises(IllegalStateTransitionError) as exc_info:
                        HelpdeskTicketService.validate_transition(from_st, to_st)
                    assert f"Transition from '{from_st}' to '{to_st}' is illegal" in str(
                        exc_info.value
                    )
                    rejected_count += 1

        assert accepted_count == 10
        assert rejected_count == 26
        assert accepted_count + rejected_count == 36

    def test_closed_and_cancelled_are_strictly_terminal(self):
        """Terminal states ('closed', 'cancelled') reject all outgoing transitions in production."""
        for terminal_st in ("closed", "cancelled"):
            for to_st in sorted(VALID_STATUSES):
                with pytest.raises(IllegalStateTransitionError):
                    HelpdeskTicketService.validate_transition(terminal_st, to_st)

    def test_reopen_exercises_production_validation(self):
        """Reopen validation accepts 'resolved' and rejects all other 5 states with domain error."""
        # 1. 'resolved' is accepted with a non-empty reason
        HelpdeskTicketService.validate_reopen(
            "resolved", reason="Customer reported issue recurring"
        )

        # 2. Reopen requires non-empty reason even from 'resolved'
        with pytest.raises(IllegalStateTransitionError) as exc_reason:
            HelpdeskTicketService.validate_reopen("resolved", reason="")
        assert "requires a non-empty reason" in str(exc_reason.value)

        # 3. All other 5 states rejected with IllegalStateTransitionError by production logic
        non_resolved_states = sorted(VALID_STATUSES - {"resolved"})
        assert len(non_resolved_states) == 5
        for st in non_resolved_states:
            with pytest.raises(IllegalStateTransitionError) as exc_st:
                HelpdeskTicketService.validate_reopen(st, reason="Valid reason")
            assert f"cannot be reopened from status '{st}'" in str(exc_st.value)


class TestHelpdeskMessageInvariants:
    def test_message_direction_constraints(self):
        party_id = uuid4()

        # agent-reply requires sender_party_id is None
        msg1 = TicketMessageCreateBody(
            message_type="agent-reply",
            body="Agent reply body",
        )
        assert msg1.sender_party_id is None

        # requester-message with sender_party_id
        msg2 = TicketMessageCreateBody(
            message_type="requester-message",
            sender_party_id=party_id,
            body="Customer reply body",
        )
        assert msg2.sender_party_id == party_id

        # internal-note requires sender_party_id is None
        msg3 = TicketMessageCreateBody(
            message_type="internal-note",
            body="Confidential internal note",
        )
        assert msg3.sender_party_id is None


class TestHelpdeskOpenApiEndpoints:
    def test_expected_endpoints_mounted(self):
        app = FastAPI()
        app.include_router(router_helpdesk)
        openapi = app.openapi()

        routes = [
            (method.upper(), path, op.get("operationId"))
            for path, methods in openapi.get("paths", {}).items()
            for method, op in methods.items()
        ]

        expected_operations = {
            ("GET", "/helpdesk/summary", "getHelpdeskSummary"),
            ("POST", "/helpdesk/tickets", "createTicket"),
            ("GET", "/helpdesk/tickets/{id}", "getTicket"),
            ("GET", "/helpdesk/tickets", "listTickets"),
            ("PATCH", "/helpdesk/tickets/{id}", "patchTicket"),
            ("POST", "/helpdesk/tickets/{id}/assign", "assignTicket"),
            ("POST", "/helpdesk/tickets/{id}/transition", "transitionTicket"),
            ("POST", "/helpdesk/tickets/{id}/reopen", "reopenTicket"),
            ("GET", "/helpdesk/tickets/{id}/resolution-cycles", "listResolutionCycles"),
            ("POST", "/helpdesk/tickets/{id}/messages", "postTicketMessage"),
            ("GET", "/helpdesk/tickets/{id}/messages", "listTicketMessages"),
            ("POST", "/helpdesk/teams", "createTeam"),
            ("GET", "/helpdesk/teams", "listTeams"),
            ("GET", "/helpdesk/teams/{team_id}/members", "listTeamMembers"),
            ("POST", "/helpdesk/teams/{id}/members", "addTeamMember"),
            ("POST", "/helpdesk/teams/{id}/members/{user_id}/deactivate", "deactivateTeamMember"),
            ("POST", "/helpdesk/sla-policies", "createSlaPolicy"),
            ("GET", "/helpdesk/sla-policies", "listSlaPolicies"),
        }

        actual_operations = {(m, p, op_id) for m, p, op_id in routes}
        assert actual_operations == expected_operations
        assert len(actual_operations) == 18


class TestHelpdeskDatetimeSerialization:
    """Permanent regression coverage for CR-HD-03 datetime serialization behavior."""

    def test_aware_utc_datetime_serializes_deterministically(self):
        """Aware UTC datetime serializes deterministically without modification."""
        now_utc = datetime(2026, 10, 9, 12, 0, 0, tzinfo=UTC)
        result = TicketCreateResult(
            id=uuid4(),
            company_id=uuid4(),
            ticket_number="TICK-00000001",
            created_at=now_utc,
        )
        assert result.created_at == now_utc
        assert result.created_at.tzinfo == UTC
        dump = result.model_dump()
        assert dump["created_at"] == now_utc

    def test_aware_non_utc_datetime_not_subject_to_host_guessing(self):
        """Aware non-UTC datetime is normalized to UTC via explicit offset, not host local time."""
        tz_offset_plus5 = timezone(timedelta(hours=5))
        dt_offset = datetime(2026, 10, 9, 15, 30, 0, tzinfo=tz_offset_plus5)
        result = TicketCreateResult(
            id=uuid4(),
            company_id=uuid4(),
            ticket_number="TICK-00000002",
            created_at=dt_offset,
        )
        assert result.created_at == dt_offset
        assert result.created_at.tzinfo == UTC
        assert result.created_at.hour == 10
        assert result.created_at.minute == 30

    def test_naive_datetime_is_never_silently_shifted_by_host_timezone(self):
        """Naive datetime is preserved without silent host-local timezone guessing.

        The old _coerce_utc_datetime called v.astimezone(UTC) on naive datetimes,
        which interpreted them as host-local time and shifted the hour depending
        on the server timezone. Standard Pydantic serialization never shifts the naive hour.
        """
        naive_dt = datetime(2026, 10, 9, 14, 0, 0)
        result = TicketCreateResult(
            id=uuid4(),
            company_id=uuid4(),
            ticket_number="TICK-00000003",
            created_at=naive_dt,
        )
        assert result.created_at == naive_dt
        assert result.created_at.hour == 14
        assert result.created_at.minute == 0
        assert result.created_at.tzinfo is None
