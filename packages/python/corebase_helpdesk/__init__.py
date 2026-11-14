"""CoreBase Helpdesk / Service Management — Phase 7 (Specification V9; ADR-0019 §5).

Phase 7 Business Module delivering:
- Support tickets with monotonic human-readable numbers ("TICK-00000001")
- Support teams and memberships with concurrency lifecycle (DEF-06)
- 24x7 SLA policies and rules with immutable snapshots at creation (DEF-02)
- Finite State Machine with 6 states and 10 legal transitions
- Resolution cycles with immutable base_due_at and trigger guards
- Public threaded messages and confidential internal notes
- Durable idempotency using deferred FK constraints (DEF-01, DEF-05)
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .api import HELPDESK_PREFIX, router_helpdesk
from .errors import (
    CompanyMismatchError,
    DefaultSlaPolicyConflictError,
    HelpdeskError,
    IdempotencyPayloadMismatchError,
    IllegalStateTransitionError,
    InactivePartyError,
    InvalidMessageDirectionError,
    InvalidSlaRulesError,
    MissingCancelReasonError,
    MissingIdempotencyKeyError,
    MissingResolutionSummaryError,
    NumberSeriesInactiveError,
    PartyNotFoundError,
    SlaPolicyNameConflictError,
    SlaPolicyNotFoundError,
    TeamNameConflictError,
    TeamNotFoundError,
    TicketNotFoundError,
    TicketTerminalStateError,
    UserNotFoundError,
    map_helpdesk_error,
)
from .events import (
    EVENT_TICKET_ASSIGNED,
    EVENT_TICKET_CREATED,
    EVENT_TICKET_MESSAGE_POSTED,
    EVENT_TICKET_REOPENED,
    EVENT_TICKET_STATUS_CHANGED,
    emit_ticket_assigned,
    emit_ticket_created,
    emit_ticket_message_posted,
    emit_ticket_reopened,
    emit_ticket_status_changed,
)
from .manifest import (
    HELPDESK_API_VERSION,
    HELPDESK_DISPLAY_NAME,
    HELPDESK_EVENTS,
    HELPDESK_MANIFEST,
    HELPDESK_MODULE_NAME,
    HELPDESK_PERMISSIONS,
    HELPDESK_VERSION,
)
from .models import (
    HelpdeskSlaPolicy,
    HelpdeskSlaRule,
    HelpdeskTeam,
    HelpdeskTeamMember,
    HelpdeskTicket,
    HelpdeskTicketIdempotency,
    HelpdeskTicketMessage,
    HelpdeskTicketResolutionCycle,
)
from .services import (
    HelpdeskSlaService,
    HelpdeskTeamService,
    HelpdeskTicketService,
    compute_cycle_resolution_sla,
    compute_first_response_sla,
)

__version__ = "0.1.0"

__all__ = [
    "EVENT_TICKET_ASSIGNED",
    "EVENT_TICKET_CREATED",
    "EVENT_TICKET_MESSAGE_POSTED",
    "EVENT_TICKET_REOPENED",
    "EVENT_TICKET_STATUS_CHANGED",
    "HELPDESK_API_VERSION",
    "HELPDESK_DISPLAY_NAME",
    "HELPDESK_EVENTS",
    "HELPDESK_MANIFEST",
    "HELPDESK_MODULE_NAME",
    "HELPDESK_PERMISSIONS",
    "HELPDESK_PREFIX",
    "HELPDESK_VERSION",
    "CompanyMismatchError",
    "DefaultSlaPolicyConflictError",
    "HelpdeskError",
    "HelpdeskSlaPolicy",
    "HelpdeskSlaRule",
    "HelpdeskSlaService",
    "HelpdeskTeam",
    "HelpdeskTeamMember",
    "HelpdeskTeamService",
    "HelpdeskTicket",
    "HelpdeskTicketIdempotency",
    "HelpdeskTicketMessage",
    "HelpdeskTicketResolutionCycle",
    "HelpdeskTicketService",
    "IdempotencyPayloadMismatchError",
    "IllegalStateTransitionError",
    "InactivePartyError",
    "InvalidMessageDirectionError",
    "InvalidSlaRulesError",
    "MissingCancelReasonError",
    "MissingIdempotencyKeyError",
    "MissingResolutionSummaryError",
    "NumberSeriesInactiveError",
    "PartyNotFoundError",
    "SlaPolicyNameConflictError",
    "SlaPolicyNotFoundError",
    "TeamNameConflictError",
    "TeamNotFoundError",
    "TicketNotFoundError",
    "TicketTerminalStateError",
    "UserNotFoundError",
    "compute_cycle_resolution_sla",
    "compute_first_response_sla",
    "emit_ticket_assigned",
    "emit_ticket_created",
    "emit_ticket_message_posted",
    "emit_ticket_reopened",
    "emit_ticket_status_changed",
    "map_helpdesk_error",
    "router_helpdesk",
]


def __getattr__(name: str) -> Any:
    """Load HTTP adapters only when explicitly requested by a deployment."""
    if name in ("HELPDESK_PREFIX", "router_helpdesk"):
        from . import api

        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
