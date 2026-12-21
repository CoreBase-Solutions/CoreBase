"""Domain-neutral in-transaction lifecycle hooks.

Allows optional connectors (e.g. Auto-GL posting) to react to module events inside
the exact same database transaction without introducing sibling module imports or
leaking domain logic into ``corebase.core``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.policy import Actor

HookHandler = Callable[[AsyncSession, Actor, dict[str, Any]], Awaitable[None]]

_HOOKS: dict[str, list[HookHandler]] = {}


def register_hook(event_name: str, handler: HookHandler) -> None:
    """Register an async hook handler (idempotent by function identity)."""
    bucket = _HOOKS.setdefault(event_name, [])
    if handler not in bucket:
        bucket.append(handler)


def clear_hooks() -> None:
    """Reset all registered hooks (used by app factory / test isolation)."""
    _HOOKS.clear()


async def emit_hook(
    event_name: str,
    session: AsyncSession,
    actor: Actor,
    payload: dict[str, Any],
) -> None:
    """Run all handlers registered for ``event_name`` within the caller's transaction."""
    for handler in list(_HOOKS.get(event_name, ())):
        await handler(session, actor, payload)
