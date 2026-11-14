"""Pydantic v2 request and response models for Helpdesk (Specification V9 §22).

All client-controlled request models enforce ConfigDict(extra="forbid") in strict
compliance with INV-15.
All concrete response schemas match Section 22.4.
"""

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ==============================================================================
# Client Request Body Models (10 total: 9 top-level, 1 nested)
# ==============================================================================


class SlaRuleCreateBody(BaseModel):
    """Nested rule definition for SLA policy creation."""

    model_config = ConfigDict(extra="forbid")

    priority: Literal["low", "medium", "high", "urgent"]
    first_response_target_seconds: int = Field(gt=0)
    resolution_target_seconds: int = Field(gt=0)


class SlaPolicyCreateBody(BaseModel):
    """Request body for creating an SLA policy with 4 priority rules."""

    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    is_default: bool = False
    rules: list[SlaRuleCreateBody] = Field(min_length=4, max_length=4)


class TeamCreateBody(BaseModel):
    """Request body for creating a support team."""

    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    lead_user_id: UUID | None = None


class TeamMemberAddBody(BaseModel):
    """Request body for adding or reactivating a team member."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID


class TicketCreateBody(BaseModel):
    """Request body for creating a support ticket."""

    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    source_channel: Literal["web", "email", "phone", "api"] = "web"
    customer_party_id: UUID
    contact_party_id: UUID | None = None
    assigned_team_id: UUID | None = None
    assigned_user_id: UUID | None = None
    sla_policy_id: UUID | None = None


class TicketUpdateBody(BaseModel):
    """Request body for updating ticket metadata (active tickets only)."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1)
    priority: Literal["low", "medium", "high", "urgent"] | None = None
    contact_party_id: UUID | None = None


class TicketAssignBody(BaseModel):
    """Request body for assigning ticket to a team and/or user."""

    model_config = ConfigDict(extra="forbid")

    assigned_team_id: UUID | None = None
    assigned_user_id: UUID | None = None


class TicketTransitionBody(BaseModel):
    """Request body for executing an FSM state transition."""

    model_config = ConfigDict(extra="forbid")

    to_status: Literal["in_progress", "pending_requester", "resolved", "closed", "cancelled"]
    resolution_summary: str | None = None
    cancel_reason: str | None = None


class TicketReopenBody(BaseModel):
    """Request body for reopening a resolved ticket."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=255)


class TicketMessageCreateBody(BaseModel):
    """Request body for posting a public message or confidential internal note."""

    model_config = ConfigDict(extra="forbid")

    message_type: Literal["agent-reply", "requester-message", "internal-note"]
    body: str = Field(min_length=1)
    sender_party_id: UUID | None = None


# ==============================================================================
# Concrete Response Models (11 total)
# ==============================================================================


class HelpdeskBaseResponse(BaseModel):
    """Base response model enforcing extra='forbid' and safe UTC normalization."""

    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _coerce_utc_datetime(cls, v: Any) -> Any:
        if isinstance(v, datetime):
            if v.tzinfo is not None:
                return v.astimezone(UTC)
            return v
        return v


class TicketCreateResult(HelpdeskBaseResponse):
    """Stable response returned on initial create (201) and idempotent replay (200)."""

    id: UUID
    company_id: UUID
    ticket_number: str
    created_at: datetime


class TicketDetailResponse(HelpdeskBaseResponse):
    """Full representation of a ticket including derived SLA compliance."""

    id: UUID
    company_id: UUID
    ticket_number: str
    title: str
    description: str
    status: str
    priority: str
    source_channel: str
    customer_party_id: UUID
    contact_party_id: UUID | None
    assigned_team_id: UUID | None
    assigned_user_id: UUID | None
    sla_policy_id: UUID | None
    first_response_target_seconds: int | None
    first_response_due_at: datetime | None
    first_responded_at: datetime | None
    first_response_sla: str
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    cancelled_at: datetime | None
    last_reopened_at: datetime | None


class TicketSummaryResponse(HelpdeskBaseResponse):
    """Compact summary of a ticket for list collections."""

    id: UUID
    company_id: UUID
    ticket_number: str
    title: str
    status: str
    priority: str
    customer_party_id: UUID
    assigned_team_id: UUID | None
    assigned_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class TicketAssignmentResponse(HelpdeskBaseResponse):
    """Response returned upon assigning or reassigning a ticket."""

    ticket_id: UUID
    assigned_team_id: UUID | None
    assigned_user_id: UUID | None
    updated_at: datetime


class TicketReopenResponse(HelpdeskBaseResponse):
    """Response returned upon reopening a resolved ticket."""

    ticket_id: UUID
    status: str
    new_cycle_number: int
    last_reopened_at: datetime
    reopened_by_user_id: UUID
    base_due_at: datetime | None
    current_due_at: datetime | None


class ResolutionCycleResponse(HelpdeskBaseResponse):
    """Representation of an individual resolution cycle attempt."""

    id: UUID
    ticket_id: UUID
    cycle_number: int
    started_at: datetime
    resolution_target_seconds: int | None
    base_due_at: datetime | None
    current_due_at: datetime | None
    paused_at: datetime | None
    accumulated_pause_seconds: int
    resolved_at: datetime | None
    resolution_summary: str | None
    abandoned_at: datetime | None
    abandon_reason: str | None
    sla_status: str
    created_at: datetime
    updated_at: datetime


class TicketMessageResponse(HelpdeskBaseResponse):
    """Representation of a threaded message or internal note."""

    id: UUID
    ticket_id: UUID
    message_type: str
    recorded_by_user_id: UUID
    sender_party_id: UUID | None
    body: str
    created_at: datetime


class TeamResponse(HelpdeskBaseResponse):
    """Representation of a support team."""

    id: UUID
    company_id: UUID
    name: str
    description: str | None
    lead_user_id: UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TeamMemberResponse(HelpdeskBaseResponse):
    """Representation of a team membership."""

    id: UUID
    team_id: UUID
    user_id: UUID
    is_active: bool
    deactivated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SlaRuleResponse(HelpdeskBaseResponse):
    """Representation of an SLA priority rule."""

    id: UUID
    priority: str
    first_response_target_seconds: int
    resolution_target_seconds: int
    created_at: datetime
    updated_at: datetime


class SlaPolicyResponse(HelpdeskBaseResponse):
    """Representation of an SLA policy and its priority rules."""

    id: UUID
    company_id: UUID
    name: str
    description: str | None
    is_default: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime
    rules: list[SlaRuleResponse]


__all__ = [
    "ResolutionCycleResponse",
    "SlaPolicyCreateBody",
    "SlaPolicyResponse",
    "SlaRuleCreateBody",
    "SlaRuleResponse",
    "TeamCreateBody",
    "TeamMemberAddBody",
    "TeamMemberResponse",
    "TeamResponse",
    "TicketAssignBody",
    "TicketAssignmentResponse",
    "TicketCreateBody",
    "TicketCreateResult",
    "TicketDetailResponse",
    "TicketMessageCreateBody",
    "TicketMessageResponse",
    "TicketReopenBody",
    "TicketReopenResponse",
    "TicketSummaryResponse",
    "TicketTransitionBody",
    "TicketUpdateBody",
]
