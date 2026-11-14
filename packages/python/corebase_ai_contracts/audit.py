"""AI audit record schema — ADR-0010, ARCHITECTURE.md §15.4.

Minimum fields for end-to-end attribution of AI actions via correlation id.
Written by the future AI runtime; Phase 0 fixes the schema.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AiAuditRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    actor: "AiAuditActor"
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    tool: str | None = Field(default=None, min_length=1)
    #: Digest (e.g. sha256) of prompt/input for forensics — never raw content.
    input_digest: str = Field(min_length=1)
    authorization_decision: Literal["allowed", "denied", "approval-required"]
    #: Platform approval id when the decision required human approval.
    approval_id: str | None = None
    correlation_id: UUID
    tenant_id: UUID
    affected_resources: list["AiAffectedResource"] = []
    outcome: Literal["success", "denied", "failed", "draft-produced"]
    cost: "AiAuditCost"
    occurred_at: datetime


class AiAuditActor(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["ai"]
    id: str = Field(min_length=1)
    on_behalf_of: str = Field(min_length=1)


class AiAffectedResource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: str = Field(min_length=1)
    id: str = Field(min_length=1)


class AiAuditCost(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


__all__ = [
    "AiAffectedResource",
    "AiAuditActor",
    "AiAuditCost",
    "AiAuditRecord",
]
