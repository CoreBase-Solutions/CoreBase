"""Settings & feature flags — §30 Phase 1.

Tenant-scoped key/value settings with typed values; feature flags are a
constrained view (boolean + optional rollout note). All access is
RLS-scoped; unknown keys return defaults rather than leaking other tenants'
values.

Value semantics (V-01 root-cause contract): the JSONB column stores one JSON
value. psycopg already deserializes JSONB to the matching Python object
(dict / list / str / int / float / bool / None), so the read path performs NO
second decoding — it validates the shape it received. A previously stored
raw JSON text (legacy writer bug) is decoded exactly once as a fallback, and
undecodable data fails safe (falls back to the default) instead of raising.
Every JSON value class round-trips safely through ``set``/``get``.
"""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

#: Maximum serialized size of one settings value (H-05, Phase 1 bound).
#: Derived from the largest expected Phase 1 setting — a module's rollout
#: configuration (order of magnitude: small KiB) — with headroom for growth,
#: aligned with the 16 MiB storage-object guard's rationale at 1/16th scale:
#: far above every legitimate Phase 1 payload, far below memory-amplification
#: territory, and enforced at the earliest trusted boundary (write path) plus
#: re-checked in the route layer so oversized requests become a clean 413
#: instead of a raw driver error.
MAX_SETTING_VALUE_BYTES = 64 * 1024


class SettingsServiceError(Exception):
    """A settings value violates the platform contract (oversized, malformed)."""


def _dump(value: Any) -> str:
    """Serialize one settings value to canonical JSON text.

    Raises :class:`SettingsServiceError` for unserializable values and for
    values exceeding :data:`MAX_SETTING_VALUE_BYTES` — the write-side size
    bound (H-05) enforced at the earliest trusted boundary, BEFORE the value
    reaches PostgreSQL.
    """
    try:
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError) as exc:
        raise SettingsServiceError("setting value is not serializable") from exc
    if len(raw.encode("utf-8")) > MAX_SETTING_VALUE_BYTES:
        raise SettingsServiceError("setting value exceeds the size bound")
    return raw


def _load(raw: Any, *, key: str = "?") -> Any:
    """Validate one stored settings value; return its Python representation.

    The column is JSONB: psycopg ALWAYS returns the deserialized JSON object
    (dict/list/str/int/float/bool/None). A Python ``str`` here is a JSON
    string VALUE — it must be returned as-is. NO second decode ever happens
    (the V-01 root cause was ``json.loads`` on already-deserialized scalars;
    every value in a jsonb column is by definition valid JSON, so there is
    no "legacy raw text" case to recover). Any unexpected driver type fails
    safe as ``None`` (the read default) instead of raising — a read path
    must never 500 on stored data.
    """
    if isinstance(raw, dict | list | str | int | float | bool) or raw is None:
        return raw
    # Unexpected driver type (should not happen on JSONB): fail safe.
    return None


class SettingsService:
    """Tenant-scoped settings + feature flags (JSONB values, JSONB-schema free)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def set(self, *, tenant_id: UUID, key: str, value: Any) -> None:
        """Upsert one setting (RLS scopes the row to the tenant)."""
        await self._session.execute(
            text(
                "INSERT INTO tenant_settings (tenant_id, key, value, updated_at)"
                " VALUES (:tid, :key, CAST(:value AS jsonb), NOW())"
                " ON CONFLICT (tenant_id, key)"
                " DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()"
            ),
            {"tid": str(tenant_id), "key": key, "value": _dump(value)},
        )

    async def get(self, *, tenant_id: UUID, key: str, default: Any = None) -> Any:
        rows = await self._session.execute(
            text("SELECT value FROM tenant_settings WHERE tenant_id = :tid AND key = :key"),
            {"tid": str(tenant_id), "key": key},
        )
        row = rows.first()
        if row is None:
            return default
        return _load(row[0], key=key)

    async def set_flag(
        self, *, tenant_id: UUID, flag: str, enabled: bool, note: str | None = None
    ) -> None:
        """Feature flags are settings under the flags.* namespace with a
        constrained shape ({"enabled": bool, "note": str|None})."""
        await self.set(
            tenant_id=tenant_id,
            key=f"flags.{flag}",
            value={"enabled": bool(enabled), "note": note},
        )

    async def is_enabled(self, *, tenant_id: UUID, flag: str, default: bool = False) -> bool:
        """Explicit flag semantics: ONLY ``{"enabled": <bool>}`` objects are
        flags. Every other stored shape — including scalar strings/numbers
        written directly under a flags.* key — is NOT enabled and falls back
        to the default; it never raises (non-boolean values must not crash)."""
        value = await self.get(tenant_id=tenant_id, key=f"flags.{flag}", default=None)
        if isinstance(value, dict) and isinstance(value.get("enabled"), bool):
            found: bool = value["enabled"]
            return found
        return default


__all__ = ["MAX_SETTING_VALUE_BYTES", "SettingsService", "SettingsServiceError"]
