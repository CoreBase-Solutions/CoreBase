"""Append-only audit log and transactional outbox services."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.models import AuditLog, OutboxEvent


class AuditService:
    """Single audit choke point — writes in the caller's active DB transaction."""

    @staticmethod
    def record(
        session: AsyncSession,
        *,
        tenant_id: UUID,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | UUID,
        payload: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            tenant_id=tenant_id,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id),
            payload=payload or {},
        )
        session.add(entry)
        return entry


class OutboxService:
    """Transactional outbox with per-tenant idempotency key deduplication."""

    @staticmethod
    async def enqueue(
        session: AsyncSession,
        *,
        tenant_id: UUID,
        event_type: str,
        idempotency_key: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        stmt = (
            pg_insert(OutboxEvent)
            .values(
                tenant_id=tenant_id,
                event_type=event_type,
                idempotency_key=idempotency_key,
                payload=payload or {},
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "idempotency_key"])
        )
        await session.execute(stmt)
