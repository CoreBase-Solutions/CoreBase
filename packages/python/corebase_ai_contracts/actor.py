"""AI actor model — ADR-0010, ARCHITECTURE.md §15.1.

AI is an actor (type "ai"), never an administrator. Explicit, revocable,
least-privilege role assignments; identity in every authz decision and audit
event; no direct DB credentials.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AiPrincipal(BaseModel):
    """AI principal bound to a tenant and an explicit human intent chain."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    actor_type: Literal["ai"]
    #: AI principal id — resolves to explicit role assignments in Phase 1 RBAC.
    id: str = Field(min_length=1)
    #: The human principal on whose behalf this AI acts (explicit intent chain).
    on_behalf_of_user_id: str = Field(min_length=1)
    #: Tenant scope is mandatory: no tenant context, no AI action (fail closed).
    tenant_id: UUID
    #: Acting company scope where fiscal behavior applies (ADR-0008).
    company_id: UUID | None = None


__all__ = ["AiPrincipal"]
