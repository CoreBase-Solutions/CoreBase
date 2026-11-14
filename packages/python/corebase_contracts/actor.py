"""Actor model and tenant context — ARCHITECTURE.md §7.2, §13.2, §15.1.

The actor is the subject of every policy check and audit event (INV-21):
PolicyService (Phase 1) consumes this contract; nothing here authorizes.

INV-14: TenantContext is carried end-to-end (HTTP → service → job → event →
webhook → AI). Construction is fail-closed: a TenantContext cannot exist
without a tenant id.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ActorType = Literal["user", "service", "ai", "system"]


class Actor(BaseModel):
    """A principal acting on the platform (§15.1: AI is an actor, never an admin)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: ActorType
    #: Platform identifier of the principal (user id, service-account id, AI principal id…).
    id: str = Field(min_length=1)
    #: Human principal whose intent initiated the action, for AI actors (§15.3).
    on_behalf_of: str | None = Field(default=None, min_length=1)
    #: Optional human-readable label for audit rendering. Never authoritative.
    display_name: str | None = Field(default=None, min_length=1)


class TenantContext(BaseModel):
    """Tenancy context carried end-to-end (INV-14).

    ``company_id`` is the fiscal boundary (ADR-0008); required wherever fiscal
    behavior resolves. ``branch_id`` is the optional operational scope.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: UUID
    company_id: UUID | None = None
    branch_id: UUID | None = None


def require_tenant_id(ctx: TenantContext) -> UUID:
    """Phase 1 fail-closed seam helper: the tenant id, guaranteed present."""
    return ctx.tenant_id


__all__ = ["Actor", "ActorType", "TenantContext", "require_tenant_id"]
