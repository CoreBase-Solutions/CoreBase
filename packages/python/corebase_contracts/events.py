"""Domain event envelope — ADR-0005, ARCHITECTURE.md §17.2.

Contracts only in Phase 0: no bus, no outbox, no dispatcher (Phase 1).
The envelope bakes in at-least-once + idempotent-consumer assumptions (INV-19)
by requiring an event id, version, and correlation id.

Wire format follows the architecture's snake_case field names.
"""

import re
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .actor import Actor

#: Event names are namespaced by owning module: `<module>.<aggregate>.<event>`.
EventName = Annotated[
    str,
    Field(pattern=r"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*){2,}$"),
]

_EVENT_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*){2,}$")


class EventEnvelope(BaseModel):
    """The integration substrate for modules, automation, webhooks, AI (§17)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    name: EventName
    #: Integer payload-schema version; breaking payload changes are new versions.
    version: int = Field(ge=1)
    tenant_id: UUID
    company_id: UUID | None = None
    occurred_at: datetime
    actor: Actor
    correlation_id: UUID
    #: Strongly typed payload — validated by the owning module's schema.
    payload: dict[str, Any]

    @field_validator("occurred_at", mode="before")
    @classmethod
    def _require_datetime(cls, v: object) -> object:
        # An envelope timestamp is produced by the emitter, never parsed ad hoc
        # from strings at the contract boundary.
        if isinstance(v, str):
            raise ValueError("occurred_at must be an aware datetime, not a string")
        return v


class DeliverySemantics(BaseModel):
    """Delivery contract every future consumer must honor (INV-19)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    guarantee: Literal["at-least-once"] = "at-least-once"
    idempotency_key: Literal["envelope.id"] = "envelope.id"
    global_ordering: Literal[False] = False


def make_envelope(
    *,
    name: str,
    tenant_id: UUID,
    actor: Actor,
    payload: dict[str, Any],
    version: int = 1,
    company_id: UUID | None = None,
    correlation_id: UUID | None = None,
    occurred_at: datetime | None = None,
) -> EventEnvelope:
    """Build a minimal, valid envelope (helper for tests and future emitters)."""
    return EventEnvelope(
        id=uuid4(),
        name=name,
        version=version,
        tenant_id=tenant_id,
        company_id=company_id,
        occurred_at=occurred_at or datetime.now().astimezone(),
        actor=actor,
        correlation_id=correlation_id or uuid4(),
        payload=payload,
    )


__all__ = ["DeliverySemantics", "EventEnvelope", "EventName", "make_envelope"]
