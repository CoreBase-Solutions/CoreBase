"""Ticket state transitions, SLA calculations and UTC clock."""

from datetime import UTC, datetime

from .errors import (
    IllegalStateTransitionError,
)

VALID_STATUSES = frozenset(
    {"open", "in_progress", "pending_requester", "resolved", "closed", "cancelled"}
)
ACTIVE_STATUSES = frozenset({"open", "in_progress", "pending_requester"})
TERMINAL_STATUSES = frozenset({"closed", "cancelled"})
LEGAL_TRANSITIONS: frozenset[tuple[str, str]] = frozenset(
    {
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
)


def validate_transition(from_status: str, to_status: str) -> None:
    """Validate that transition from from_status to to_status is legal (Specification V9 §12.2)."""
    if (from_status, to_status) not in LEGAL_TRANSITIONS:
        raise IllegalStateTransitionError(
            f"Transition from '{from_status}' to '{to_status}' is illegal"
        )


def _utcnow() -> datetime:
    return datetime.now(UTC)


def compute_first_response_sla(
    first_response_due_at: datetime | None,
    first_responded_at: datetime | None,
    now: datetime,
) -> str:
    """Compute derived first-response SLA condition dynamically (Specification V9 §15.3)."""
    if first_response_due_at is None:
        return "NO_SLA"
    if first_responded_at is not None:
        if first_responded_at <= first_response_due_at:
            return "MET"
        return "BREACHED"
    if now > first_response_due_at:
        return "BREACHED"
    return "PENDING"


def compute_cycle_resolution_sla(
    base_due_at: datetime | None,
    current_due_at: datetime | None,
    resolved_at: datetime | None,
    abandoned_at: datetime | None,
    now: datetime,
) -> str:
    """Compute derived resolution SLA condition dynamically per cycle (Specification V9 §15.4)."""
    if base_due_at is None or current_due_at is None:
        return "NO_SLA"
    if abandoned_at is not None:
        return "ABANDONED"
    if resolved_at is not None:
        if resolved_at <= current_due_at:
            return "MET"
        return "BREACHED"
    if now > current_due_at:
        return "BREACHED"
    return "PENDING"
