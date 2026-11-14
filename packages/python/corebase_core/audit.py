"""AuditService — the audit choke point (§54, INV-08).

- Append-only: no UPDATE/DELETE path exists in code; DB-level guards in the
  migration revoke those privileges from the runtime role and an audit
  trigger rejects updates/deletes.
- Security-sensitive events are hash-chained: each chain entry embeds
  SHA-256(prev_hash || canonical(entry)) — tampering with any entry or
  reordering breaks every subsequent hash.
- Canonical serialization: deterministic JSON (sorted keys, compact
  separators, UTC timestamps) — identical inputs produce identical hashes.
"""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

#: Event names that MUST be hash-chained (security-sensitive, §54).
SECURITY_SENSITIVE = frozenset(
    {
        "corebase.audit.login_succeeded",
        "corebase.audit.login_failed",
        "corebase.audit.session_revoked",
        "corebase.audit.permission_granted",
        "corebase.audit.permission_revoked",
        "corebase.audit.module_registered",
        "corebase.audit.module_made_available",
        "corebase.audit.module_installed",
        "corebase.audit.module_enabled",
        "corebase.audit.module_disabled",
        "corebase.audit.permission_consent_granted",
        "corebase.audit.approval_decided",
        "corebase.audit.tenant_context_violation",
    }
)

#: Genesis hash for every tenant's chain (SHA-256 of the empty string).
GENESIS = hashlib.sha256(b"").hexdigest()


def canonical_json(data: Any) -> str:
    """Deterministic JSON: sorted keys, compact separators, no extra whitespace."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def canonical_timestamp(dt: datetime) -> str:
    """UTC ISO-8601 with milliseconds (§54 deterministic rendering)."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt.isoformat(timespec="milliseconds") + "Z"


def _parse_canonical_timestamp(value: str) -> datetime | None:
    """Parse a canonical timestamp string; None when it is not canonical."""
    try:
        naive = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")
    except (TypeError, ValueError):
        return None
    return naive.replace(tzinfo=UTC)


def next_chain_timestamp(now: datetime, prev_occurred_at: str | None) -> str:
    """Canonical occurred_at for the NEXT chained entry (F-02 canonical order).

    The hash chain is verified in ``(occurred_at, id)`` order, but the order
    in which chained entries are CONSTRUCTED is the advisory-lock acquisition
    order. To keep both identical:

    - ``occurred_at`` for chained entries is captured AFTER the tenant lock is
      acquired (never before — a writer that waits for the lock must not stamp
      a timestamp older than the entry it links to); and
    - the result is STRICTLY MONOTONIC per tenant chain: when the wall clock
      has not advanced past the previous chained entry (same millisecond,
      backwards clock adjustment, skew between processes), the timestamp is
      advanced to ``previous + 1ms``.

    With strictly increasing occurred_at values, canonical verification order
    equals construction order and the random ``id`` tiebreaker is never
    load-bearing.
    """
    candidate = canonical_timestamp(now)
    if prev_occurred_at is None:
        return candidate
    prev_dt = _parse_canonical_timestamp(prev_occurred_at)
    cand_dt = _parse_canonical_timestamp(candidate)
    if prev_dt is None or cand_dt is None:
        # Unparseable previous value: fall back to the wall clock rather than
        # break audit writability (chain verification still embeds both raw
        # strings, so integrity is unaffected).
        return candidate
    if cand_dt <= prev_dt:
        return canonical_timestamp(prev_dt + timedelta(milliseconds=1))
    return candidate


def chain_digest(prev_hash: str, entry: dict[str, Any]) -> str:
    """SHA-256(prev_hash || canonical(entry)) — the chain link function."""
    return hashlib.sha256((prev_hash + canonical_json(entry)).encode()).hexdigest()


def tenant_chain_lock_key(tenant_id: UUID) -> int:
    """Deterministic advisory-lock key for a tenant's audit chain.

    Derived from the UUID's integer value (stable across processes/restarts;
    NEVER ``hash()`` — Python string hashing is randomized per process). The
    top bit is masked to keep the key within PostgreSQL's signed bigint range.
    Different tenants derive different keys with overwhelming probability, so
    tenants never serialize against each other.
    """
    return tenant_id.int & ((1 << 63) - 1)


class AuditRecord(BaseModel):
    """One append-only audit entry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    tenant_id: UUID
    actor_type: str
    actor_id: str
    actor_on_behalf_of: str | None
    action: str
    resource_type: str
    resource_id: str | None
    context: dict[str, Any]
    occurred_at: str  # canonical timestamp string
    chain_hash: str | None  # present iff security-sensitive
    prev_chain_hash: str | None

    def chain_body(self) -> dict[str, Any]:
        """The exact entry shape covered by the chain digest (chain_hash=None)."""
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "actor_type": self.actor_type,
            "actor_id": self.actor_id,
            "actor_on_behalf_of": self.actor_on_behalf_of,
            "action": self.action,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "context": self.context,
            "occurred_at": self.occurred_at,
            "chain_hash": None,
            "prev_chain_hash": self.prev_chain_hash,
        }


class AuditService:
    """Writes audit records inside the caller's transaction (atomic, §56-style)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _latest_chain_entry(self, tenant_id: UUID) -> tuple[str | None, str | None]:
        """Latest chained entry: ``(chain_hash, occurred_at)`` or ``(None, None)``."""
        row = await self._session.execute(
            text(
                "SELECT chain_hash, occurred_at FROM audit_log "
                "WHERE tenant_id = :tid AND chain_hash IS NOT NULL "
                "ORDER BY occurred_at DESC, id DESC LIMIT 1"
            ),
            {"tid": str(tenant_id)},
        )
        found = row.first()
        if found is None:
            return None, None
        chain_hash = found[0]
        occurred_at = (
            canonical_timestamp(found[1]) if isinstance(found[1], datetime) else str(found[1])
        )
        return (chain_hash if chain_hash is not None else None), occurred_at

    async def record(
        self,
        *,
        tenant_id: UUID,
        actor_type: str,
        actor_id: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        actor_on_behalf_of: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> AuditRecord:
        """Append one audit record; security-sensitive actions are chained."""
        is_sensitive = action in SECURITY_SENSITIVE
        now = datetime.now(UTC)
        occurred_at = canonical_timestamp(now)
        prev_hash: str | None = None

        if is_sensitive:
            # Chain-concurrency guard (F-02): serialize same-tenant chained
            # writes with a TRANSACTION-scoped advisory lock so two concurrent
            # events can never read the same previous hash and fork the chain.
            # - deterministic key derived from the tenant UUID (no hash());
            # - tenant-specific: different tenants never contend;
            # - transaction lifetime: released at commit/rollback — no manual
            #   unlock, no cross-connection leak;
            # - single lock per transaction → no deadlock surface;
            # - process-safe: enforced by PostgreSQL, not in Python — every
            #   worker/process is covered.
            # The lock is re-entrant within one transaction, so recording
            # several sensitive events in one transaction never deadlocks.
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": tenant_chain_lock_key(tenant_id)},
            )
            prev_hash, prev_occurred_at = await self._latest_chain_entry(tenant_id)
            if prev_hash is None:
                prev_hash = GENESIS
            # Canonical ordering (F-02): the chained timestamp is stamped NOW
            # — after the lock — and is strictly monotonic per tenant, so the
            # (occurred_at, id) verification order equals construction order.
            occurred_at = next_chain_timestamp(now, prev_occurred_at)

        rec = AuditRecord(
            id=uuid4(),
            tenant_id=tenant_id,
            actor_type=actor_type,
            actor_id=actor_id,
            actor_on_behalf_of=actor_on_behalf_of,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            context=dict(context or {}),
            occurred_at=occurred_at,
            chain_hash=None,
            prev_chain_hash=prev_hash if is_sensitive else None,
        )

        if is_sensitive:
            body = rec.chain_body()
            rec = rec.model_copy(update={"chain_hash": chain_digest(prev_hash or GENESIS, body)})

        await self._session.execute(
            text(
                "INSERT INTO audit_log (id, tenant_id, actor_type, actor_id, actor_on_behalf_of,"
                " action, resource_type, resource_id, context, occurred_at, chain_hash,"
                " prev_chain_hash)"
                " VALUES (:id, :tenant_id, :actor_type, :actor_id, :actor_on_behalf_of,"
                " :action, :resource_type, :resource_id, CAST(:context AS jsonb),"
                " :occurred_at, :chain_hash, :prev_chain_hash)"
            ),
            {
                "id": str(rec.id),
                "tenant_id": str(rec.tenant_id),
                "actor_type": rec.actor_type,
                "actor_id": rec.actor_id,
                "actor_on_behalf_of": rec.actor_on_behalf_of,
                "action": rec.action,
                "resource_type": rec.resource_type,
                "resource_id": rec.resource_id,
                "context": canonical_json(rec.context),
                "occurred_at": rec.occurred_at,
                "chain_hash": rec.chain_hash,
                "prev_chain_hash": rec.prev_chain_hash,
            },
        )
        return rec


async def verify_chain(session: AsyncSession, tenant_id: UUID) -> tuple[bool, str | None]:
    """Recompute the tenant's hash chain; return (ok, first_broken_entry_id).

    Reads the security-sensitive chain in canonical order and re-derives each
    hash. Any tampering (edit, delete, reorder) yields ok=False.
    """
    rows = await session.execute(
        text(
            "SELECT id, actor_type, actor_id, actor_on_behalf_of, action, resource_type,"
            " resource_id, context, occurred_at, chain_hash, prev_chain_hash"
            " FROM audit_log WHERE tenant_id = :tid AND chain_hash IS NOT NULL"
            " ORDER BY occurred_at ASC, id ASC"
        ),
        {"tid": str(tenant_id)},
    )
    prev_expected: str | None = None
    for row in rows:
        (
            entry_id,
            actor_type,
            actor_id,
            on_behalf,
            action,
            resource_type,
            resource_id,
            context,
            occurred_at,
            chain_hash,
            prev_hash,
        ) = row
        expected_prev = prev_expected if prev_expected is not None else GENESIS
        if prev_hash != expected_prev:
            return False, str(entry_id)
        body = {
            "id": str(entry_id),
            "tenant_id": str(tenant_id),
            "actor_type": actor_type,
            "actor_id": actor_id,
            "actor_on_behalf_of": on_behalf,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "context": json.loads(context) if isinstance(context, str) else context,
            "occurred_at": canonical_timestamp(occurred_at)
            if isinstance(occurred_at, datetime)
            else occurred_at,
            "chain_hash": None,
            "prev_chain_hash": prev_hash,
        }
        if chain_digest(prev_hash, body) != chain_hash:
            return False, str(entry_id)
        prev_expected = chain_hash
    return True, None


__all__ = [
    "GENESIS",
    "SECURITY_SENSITIVE",
    "AuditRecord",
    "AuditService",
    "canonical_json",
    "canonical_timestamp",
    "chain_digest",
    "next_chain_timestamp",
    "tenant_chain_lock_key",
    "verify_chain",
]
