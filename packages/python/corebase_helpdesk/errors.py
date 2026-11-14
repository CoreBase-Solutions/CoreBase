"""Helpdesk domain errors and RFC 7807 problem details mapping (Specification V9 §23).

Controlled-error doctrine (§6): domain violations map to 400/404/409/422 — never a 500;
schema violations map to 422 at the API boundary.
NotFoundError subclasses carry anti-oracle semantics (cross-tenant rows invisible).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import HTTPException


class HelpdeskError(ValueError):
    """Base exception for all Helpdesk domain errors."""


class TicketNotFoundError(HelpdeskError):
    """Referenced ticket is invisible or non-existent in this tenant (404)."""


class TeamNotFoundError(HelpdeskError):
    """Referenced team is invisible or non-existent in this tenant (404)."""


class SlaPolicyNotFoundError(HelpdeskError):
    """Referenced SLA policy is invisible or non-existent in this tenant (404)."""


class UserNotFoundError(HelpdeskError):
    """Referenced user does not exist in this tenant (400)."""


class PartyNotFoundError(HelpdeskError):
    """Referenced party does not exist in this tenant (400)."""


class InactivePartyError(HelpdeskError):
    """Referenced party is deactivated or inactive (400)."""


class CompanyMismatchError(HelpdeskError):
    """Resource belongs to a different fiscal company (400)."""


class InvalidMessageDirectionError(HelpdeskError):
    """Message direction invariants violated: sender_party_id alignment (400)."""


class MissingResolutionSummaryError(HelpdeskError):
    """Transition to resolved requires a non-empty resolution summary (400)."""


class MissingCancelReasonError(HelpdeskError):
    """Transition to cancelled requires a non-empty cancel reason (400)."""


class IllegalStateTransitionError(HelpdeskError):
    """FSM transition is illegal from current status (409)."""


class TicketTerminalStateError(HelpdeskError):
    """Ticket is in a terminal or immutable state and cannot be modified (409)."""


class IdempotencyPayloadMismatchError(HelpdeskError):
    """Idempotency key re-used with a different request payload hash (409)."""


class NumberSeriesInactiveError(HelpdeskError):
    """Number series exists but is marked inactive; manual intervention required (409)."""


class TeamNameConflictError(HelpdeskError):
    """Team with this name already exists in this company (409)."""


class SlaPolicyNameConflictError(HelpdeskError):
    """SLA policy with this name already exists in this company (409)."""


class DefaultSlaPolicyConflictError(HelpdeskError):
    """An active default SLA policy already exists for this company (409)."""


class MissingIdempotencyKeyError(HelpdeskError):
    """Idempotency-Key header is missing or empty on ticket creation (422)."""


class InvalidSlaRulesError(HelpdeskError):
    """SLA policy must contain exactly 4 rules covering low, medium, high, urgent (422)."""


def map_helpdesk_error(exc: Exception) -> HTTPException:
    """Translate known domain errors; unexpected failures must not leak details."""
    from fastapi import HTTPException, status

    if isinstance(exc, (TicketNotFoundError, TeamNotFoundError, SlaPolicyNotFoundError)):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(
        exc,
        (
            IllegalStateTransitionError,
            TicketTerminalStateError,
            IdempotencyPayloadMismatchError,
            NumberSeriesInactiveError,
            TeamNameConflictError,
            SlaPolicyNameConflictError,
            DefaultSlaPolicyConflictError,
        ),
    ):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, (MissingIdempotencyKeyError, InvalidSlaRulesError)):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    if isinstance(
        exc,
        (
            CompanyMismatchError,
            InvalidMessageDirectionError,
            MissingResolutionSummaryError,
            MissingCancelReasonError,
            UserNotFoundError,
            PartyNotFoundError,
            InactivePartyError,
        ),
    ):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, HelpdeskError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An unexpected error occurred",
    )


__all__ = [
    "CompanyMismatchError",
    "DefaultSlaPolicyConflictError",
    "HelpdeskError",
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
    "map_helpdesk_error",
]
