"""Stable identities for retryable Purchase draft creation."""

import json
from typing import Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def lock_create_id(
    session: AsyncSession,
    kind: Literal["order", "rfq"],
    tenant_id: UUID,
    actor_id: str,
    request_key: UUID,
) -> UUID:
    # Keep this namespace stable so saved documents remain recoverable.
    identity = uuid5(
        NAMESPACE_URL,
        json.dumps(
            ["corebase.purchase.create.v1", kind, str(tenant_id), actor_id, str(request_key)],
            separators=(",", ":"),
        ),
    )
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": str(identity)},
    )
    return identity


def saved_line_values(lines: list[dict[str, Any]]) -> list[dict[str, str | None]]:
    return [
        {field: str(value) if value is not None else None for field, value in line.items()}
        for line in lines
    ]
