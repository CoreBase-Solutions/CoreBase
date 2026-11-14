"""Jobs / scheduler — ARCHITECTURE.md §17.4, §30 Phase 1 (TaskQueue port).

The port is language-agnostic (ADR-0005); the Phase 1 default implementation
is PostgreSQL-backed with an in-process worker. Jobs carry an explicit
tenant/company scope; workers re-derive tenant context at execution time
(§56) — the claim loop enumerates the tenant registry (runtime-readable,
migration 0002), claims due jobs inside each tenant's own RLS-scoped session,
and executes handlers within that context. No ambient state, no bypass path.

System jobs (``tenant_id IS NULL``) are infrastructure-level (e.g. garbage
collection); RLS predicates in migration 0003 let any session READ NULL
tenant_id rows, so the platform can claim and run them without any tenant
scope — without granting the runtime role any bypass capability. INSERTING
system jobs is a PRIVILEGED act: the 0003 WITH CHECK clause requires a real
tenant context, so NULL-tenant jobs are written only through the explicit
maintenance path (``maintenance_session`` / migrator role). Runtime code
always enqueues tenant-scoped jobs.
"""

import asyncio  # noqa: F401 - worker loop lands with the API process
import logging
from collections.abc import Awaitable as _Awaitable  # noqa: F401
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .db import get_session_factory, tenant_session
from .settings import Settings

logger = logging.getLogger(__name__)

Handler = Callable[..., Any]


@dataclass
class Job:
    """One scheduled job with its trusted tenant scope."""

    id: UUID
    name: str
    tenant_id: UUID | None
    company_id: UUID | None
    branch_id: UUID | None
    payload: dict[str, Any]
    run_at: datetime
    max_attempts: int
    attempts: int = 0


@dataclass
class TaskQueue:
    """The Phase 1 port: enqueue + registered handlers + due-job claiming.

    ``FOR UPDATE SKIP LOCKED`` claiming makes concurrent workers safe without
    a broker (no Kafka/Redis per §33.2). Claim/execution happen inside each
    tenant's RLS-scoped session — a worker never sees another tenant's jobs.
    """

    handlers: dict[str, Handler] = field(default_factory=dict)

    def register(self, job_name: str, handler: Handler) -> None:
        self.handlers[job_name] = handler

    async def enqueue(
        self,
        session: AsyncSession,
        *,
        name: str,
        payload: dict[str, Any],
        tenant_id: UUID | None,
        company_id: UUID | None = None,
        branch_id: UUID | None = None,
        delay_seconds: int = 0,
        max_attempts: int = 5,
    ) -> UUID:
        """Insert a job in the caller's transaction (atomic with domain change)."""
        if tenant_id is not None:
            is_active = (
                await session.execute(
                    text("SELECT 1 FROM tenants WHERE id = :tid AND disabled_at IS NULL"),
                    {"tid": str(tenant_id)},
                )
            ).scalar()
            if not is_active:
                raise ValueError(f"Cannot enqueue job for inactive or disabled tenant {tenant_id}")

        job_id = uuid4()
        run_at = datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=delay_seconds)
        await session.execute(
            text(
                "INSERT INTO jobs (id, name, payload, tenant_id, company_id, branch_id,"
                " run_at, max_attempts, attempts)"
                " VALUES (:id, :name, CAST(:payload AS jsonb), :tenant_id, :company_id,"
                " :branch_id, :run_at, :max_attempts, 0)"
            ),
            {
                "id": str(job_id),
                "name": name,
                "payload": _dump(payload),
                "tenant_id": str(tenant_id) if tenant_id else None,
                "company_id": str(company_id) if company_id else None,
                "branch_id": str(branch_id) if branch_id else None,
                "run_at": run_at,
                "max_attempts": max_attempts,
            },
        )
        return job_id

    async def _scan_tenants(self, settings: Settings) -> list[UUID | None]:
        """Tenant registry ids for active tenants (+ None for system-level jobs)."""
        factory = get_session_factory(settings)
        async with factory() as session:
            rows = (
                await session.execute(
                    text("SELECT id FROM tenants WHERE disabled_at IS NULL ORDER BY id ASC")
                )
            ).all()
        return [UUID(str(r[0])) for r in rows] + [None]

    async def claim_due(self, settings: Settings, tenant_id: UUID | None) -> list[Job]:
        """Atomically claim due jobs for ONE tenant scope (SKIP LOCKED).

        Runs inside that tenant's RLS-scoped session: the claim itself is the
        tenant re-derivation (§56). ``tenant_id=None`` claims system jobs only.
        """
        if tenant_id is not None:
            factory = get_session_factory(settings)
            async with factory() as session:
                is_active = (
                    await session.execute(
                        text("SELECT 1 FROM tenants WHERE id = :tid AND disabled_at IS NULL"),
                        {"tid": str(tenant_id)},
                    )
                ).scalar()
            if not is_active:
                return []

        async with tenant_session(settings, tenant_id) as s:
            rows = (
                await s.execute(
                    text(
                        "UPDATE jobs SET attempts = attempts + 1"
                        " WHERE id IN ("
                        "  SELECT id FROM jobs WHERE run_at <= NOW()"
                        "  AND finished_at IS NULL AND attempts < max_attempts"
                        "  AND tenant_id IS NOT DISTINCT FROM :tid"
                        "  ORDER BY run_at ASC LIMIT :limit"
                        "  FOR UPDATE SKIP LOCKED)"
                        " RETURNING id, name, payload, tenant_id, company_id, branch_id,"
                        " run_at, max_attempts, attempts"
                    ),
                    {"tid": str(tenant_id) if tenant_id else None, "limit": 10},
                )
            ).all()
            return [
                Job(
                    id=r[0],
                    name=r[1],
                    payload=(r[2] if isinstance(r[2], dict) else _load(r[2])) or {},
                    tenant_id=r[3],
                    company_id=r[4],
                    branch_id=r[5],
                    run_at=r[6],
                    max_attempts=r[7],
                    attempts=r[8],
                )
                for r in rows
            ]

    async def mark_done(self, settings: Settings, job_id: UUID, tenant_id: UUID | None) -> None:
        async with tenant_session(settings, tenant_id) as s:
            await s.execute(
                text("UPDATE jobs SET finished_at = NOW() WHERE id = :id"), {"id": str(job_id)}
            )

    async def mark_failed(
        self, settings: Settings, job_id: UUID, tenant_id: UUID | None, error: str
    ) -> None:
        """Record the failure; job is retried (30s backoff) until max_attempts."""
        async with tenant_session(settings, tenant_id) as s:
            await s.execute(
                text(
                    "UPDATE jobs SET last_error = :err,"
                    " run_at = NOW() + INTERVAL '30 seconds'"
                    " WHERE id = :id"
                ),
                {"err": error[:2000], "id": str(job_id)},
            )

    async def run_due_once(self, settings: Settings) -> int:
        """Claim + execute all due jobs once (per tenant scope). Returns the
        number of successfully executed jobs."""
        executed = 0
        for tenant_id in await self._scan_tenants(settings):
            for job in await self.claim_due(settings, tenant_id):
                if job.tenant_id is not None and job.tenant_id != tenant_id:
                    # Defense in depth: the claim is scoped, but never execute a
                    # job whose tenant row disagrees with the claim context —
                    # re-derivation must match (§56) or the job is skipped.
                    continue
                handler = self.handlers.get(job.name)
                try:
                    if handler is None:
                        raise KeyError(f"no handler registered for job {job.name!r}")
                    result = handler(**(job.payload or {}))
                    if hasattr(result, "__await__"):
                        await result
                except Exception as exc:
                    logger.exception("job %s (%s) failed", job.id, job.name)
                    await self.mark_failed(settings, job.id, tenant_id, str(exc))
                else:
                    await self.mark_done(settings, job.id, tenant_id)
                    executed += 1
        return executed


def _dump(data: Any) -> str:
    import json

    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def _load(raw: Any) -> Any:
    import json

    return json.loads(raw) if isinstance(raw, str) else raw


__all__ = ["Job", "TaskQueue"]
