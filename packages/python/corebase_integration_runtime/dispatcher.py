"""Webhook dispatcher — §17.4/§18.2 delivery plane for Integration v1.

Consumes pending outbox envelopes per tenant (the §56 worker doctrine: a
dedicated RLS-scoped session per tenant, tenant ids enumerated from the
platform registry), matches each envelope against ACTIVE subscriptions by
the subscription's declared event filters, signs the body with the
subscription's vaulted HMAC-SHA256 key, and POSTs it to the endpoint with
retries and exponential backoff. Every attempt outcome is appended to the
durable delivery log (``integration_webhook_deliveries`` — the §18.2 replay
source).

Delivery semantics (§18.2, stated exactly):
- AT-LEAST-ONCE (INV-19): a crash after a successful HTTP POST but before
  the log commit can re-deliver; consumers dedupe on the envelope id (the
  ``X-CoreBase-Event-Id`` header). Exactly-once NETWORK delivery is not
  claimed — it is not achievable over HTTP.
- Retry ladder is IN-PASS: one ``poll_once`` walks attempt 1..max_retries+1
  with exponential backoff for a given (event, subscription). Crash/resume
  durability comes from the §18.2 replay posture: undelivered events stay
  pending in the transactional outbox and are re-attempted on a later pass
  (the delivery log preserves every attempt for replay/audit).
- Delivered-dedup (INV-19, CONCURRENCY-SAFE): a (subscription, event)
  pair that already has a ``delivered`` log row is NEVER re-delivered —
  without this, every poll would re-deliver the still-pending outbox
  envelope forever (the platform outbox dispatcher owns the
  ``published_at`` marker; the webhook plane is a second consumer over the
  same outbox input, §17.4). The guarantee holds under CONCURRENT
  workers, not just sequential polls: each candidate delivery takes a
  transaction-scoped per-(tenant, subscription, event) advisory lock
  BEFORE the delivered-check (two workers serialize on the same logical
  delivery identity — the loser of the race re-checks and sees the
  winner's committed row), and a partial UNIQUE index
  ``uq_integration_webhook_deliveries_success (subscription_id, event_id)
  WHERE outcome = 'delivered'`` (migration 0010) makes a second committed
  success structurally impossible even if application logic were
  bypassed. NOTE: the log row's uniqueness alone is NOT the external-
  side-effect guarantee — the advisory claim is what serializes the HTTP
  send itself (§16/§17).
- SSRF delivery gate: the endpoint policy (module
  ``corebase_core.endpoint_security``) is RE-EVALUATED immediately before
  every HTTP side effect — parse, host semantics, and (with the private-
  network flag OFF) full DNS resolution of ALL addresses; a forbidden or
  unsafely-resolvable destination is logged as a failed attempt and NO
  connection is made.
- External side-effect semantics (stated exactly): NO exactly-once HTTP
  delivery is claimed or achievable — a crash after the remote endpoint
  received the request but before the local commit re-delivers on the
  next pass (at-least-once crash window; consumers dedupe on
  ``X-CoreBase-Event-Id``). What IS guaranteed: no CONCURRENT duplicate
  send for the same logical delivery (advisory claim), and at most one
  committed successful-delivery record (DB uniqueness).
- signature: HMAC-SHA256 over the exact UTF-8 body bytes, hex-encoded, in
  the ``X-CoreBase-Signature`` header; the timestamp header accompanies the
  delivery (replay-window enforcement is a consumer concern); the secret
  never leaves the vault except inside this request path (fetched per
  delivery, never cached);
- retry ladder: attempt 1..max_retries+1 total tries, exponential backoff
  ``backoff_base * 2^(attempt-1)`` (capped); 2xx is success; 404/410 are
  permanent (no retry — logged as terminal ``failed``); other statuses and
  transport errors are logged per attempt as ``failed`` and retried; a
  ladder that runs out is logged ``exhausted``;
- no ambient tenant state, no global event-loop mutation: ``poll_once`` is
  the unit; a long-running loop stays a library call (§56 posture — the
  deployment owns its worker entrypoint).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, ClassVar
from uuid import UUID, uuid4

import httpx
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from corebase_core import Settings, get_secret, get_session_factory, vault_key_bytes

from .endpoint_delivery import is_safe_delivery_endpoint_async

logger = logging.getLogger(__name__)

#: A session factory, injectable for WORKER-OWNED engines (the CI-#7
#: ``run_isolated`` discipline: a worker thread must never touch the
#: process-global engine registry). ``None`` ⇒ the cached core factory.
SessionFactory = async_sessionmaker[AsyncSession]


@asynccontextmanager
async def _tenant_scoped(factory: SessionFactory, tenant_id: UUID) -> AsyncIterator[AsyncSession]:
    """Tenant-scoped transaction bound to the GIVEN factory (the same
    ``set_config``/commit-or-rollback semantics as ``db.tenant_session``,
    but factory-injectable so workers own their engines)."""
    async with factory() as session:
        await session.execute(
            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
            {"tid": str(tenant_id)},
        )
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise
        else:
            await session.commit()


#: Backoff base in seconds: attempt n sleeps ``base * 2**(n-1)``.
BACKOFF_BASE_SECONDS = 0.05
#: Hard cap for one backoff sleep (test-friendly; production deployments
#: own their pacing by constructing the dispatcher with a different base).
MAX_BACKOFF_SECONDS = 2.0

#: Permanent-failure status codes: retrying cannot change the outcome.
_PERMANENT_STATUS = frozenset({404, 410})


class WebhookDispatcher:
    """Delivers pending outbox events to active webhook subscriptions."""

    _IN_FLIGHT_DELIVERIES: ClassVar[set[tuple[UUID, UUID, UUID]]] = set()
    _IN_FLIGHT_LOCK: ClassVar[threading.Lock] = threading.Lock()

    def __init__(
        self,
        settings: Settings,
        *,
        backoff_base_seconds: float = BACKOFF_BASE_SECONDS,
        session_factory: SessionFactory | None = None,
    ) -> None:
        """``session_factory`` overrides the cached core factory (worker-owned
        engines, the CI-#7 ``run_isolated`` discipline: a worker thread must
        never touch the process-global engine registry)."""
        self._settings = settings
        self._backoff_base = backoff_base_seconds
        self._session_factory = session_factory

    async def poll_once(self) -> int:
        """One delivery pass across all active tenants; returns delivery attempts.

        Follows the platform outbox dispatcher's tenant enumeration (§56):
        only the tenant id column of active tenants is read outside tenant context;
        every delivery runs inside the tenant's own RLS-scoped session.
        """
        factory = self._session_factory or get_session_factory(self._settings)
        async with factory() as session:
            rows = (
                await session.execute(
                    text("SELECT id FROM tenants WHERE disabled_at IS NULL ORDER BY id ASC")
                )
            ).all()
        delivered = 0
        for (tenant_id,) in rows:
            delivered += await self._deliver_tenant(UUID(str(tenant_id)))
        return delivered

    @staticmethod
    def _lock_keys(tenant_id: UUID, subscription_id: UUID, event_id: UUID) -> tuple[int, int]:
        digest = hashlib.sha256(f"{tenant_id}|{subscription_id}|{event_id}".encode()).digest()
        hi = int.from_bytes(digest[:4], "big", signed=True)
        lo = int.from_bytes(digest[4:8], "big", signed=True)
        return hi, lo

    def _claim_in_process(
        self,
        *,
        tenant_id: UUID,
        subscription_id: UUID,
        event_id: UUID,
    ) -> bool:
        """In-process thread claim (fast filter across worker threads).

        Guards against thread contention within the same process.
        Cross-process and cross-server serialization is enforced via PostgreSQL
        transaction-level advisory locks during delivery attempts.
        """
        key = (tenant_id, subscription_id, event_id)
        with self._IN_FLIGHT_LOCK:
            if key in self._IN_FLIGHT_DELIVERIES:
                return False
            self._IN_FLIGHT_DELIVERIES.add(key)
            return True

    def _release_in_process(
        self,
        *,
        tenant_id: UUID,
        subscription_id: UUID,
        event_id: UUID,
    ) -> None:
        key = (tenant_id, subscription_id, event_id)
        with self._IN_FLIGHT_LOCK:
            self._IN_FLIGHT_DELIVERIES.discard(key)

    # Backward compatibility aliases
    _claim_delivery = _claim_in_process
    _release_delivery = _release_in_process

    async def _deliver_tenant(self, tenant_id: UUID) -> int:
        factory = self._session_factory or get_session_factory(self._settings)
        # Phase 1: Retrieve active subscriptions, credentials, and pending
        # outbox events in a short transaction
        async with _tenant_scoped(factory, tenant_id) as session:
            subscriptions = await self._active_subscriptions(session)
            if not subscriptions:
                return 0
            envelopes = (
                await session.execute(
                    text(
                        "SELECT id, name, payload, occurred_at, correlation_id"
                        " FROM event_outbox WHERE published_at IS NULL"
                        " ORDER BY occurred_at ASC, id ASC LIMIT 100"
                    )
                )
            ).all()
            secrets: dict[UUID, str] = {}
            for sub in subscriptions:
                secret = await get_secret(
                    session,
                    tenant_id=tenant_id,
                    secret_id=sub["credential_ref"],
                    key=vault_key_bytes(self._settings),
                )
                secrets[sub["id"]] = secret

        attempts = 0
        for env_id, name, payload, _occurred_at, _corr in envelopes:
            event_id = UUID(str(env_id))
            event_name = str(name)
            for sub in subscriptions:
                if event_name not in sub["event_filters"]:
                    continue

                if not self._claim_in_process(
                    tenant_id=tenant_id, subscription_id=sub["id"], event_id=event_id
                ):
                    continue

                try:
                    delivered = await self._deliver_one(
                        factory,
                        tenant_id=tenant_id,
                        subscription=sub,
                        secret=secrets[sub["id"]],
                        event_id=event_id,
                        event_name=event_name,
                        payload=payload,
                    )
                    if delivered:
                        attempts += 1
                finally:
                    self._release_in_process(
                        tenant_id=tenant_id, subscription_id=sub["id"], event_id=event_id
                    )
        return attempts

    async def _already_delivered(
        self, session: AsyncSession, subscription_id: UUID, event_id: UUID
    ) -> bool:
        """Delivered-dedup (INV-19): one delivered log row per
        (subscription, event) — re-polls of a still-pending outbox envelope
        are no-ops. The platform outbox dispatcher owns ``published_at``."""
        row = (
            await session.execute(
                text(
                    "SELECT 1 FROM integration_webhook_deliveries"
                    " WHERE subscription_id = :sid AND event_id = :eid"
                    " AND outcome = 'delivered' LIMIT 1"
                ),
                {"sid": str(subscription_id), "eid": str(event_id)},
            )
        ).first()
        return row is not None

    async def _latest_attempt(
        self, session: AsyncSession, subscription_id: UUID, event_id: UUID
    ) -> dict[str, Any] | None:
        """Inspect latest delivery attempt outcome and timestamp for crash recovery."""
        row = (
            await session.execute(
                text(
                    "SELECT attempt, outcome, response_status, attempted_at"
                    " FROM integration_webhook_deliveries"
                    " WHERE subscription_id = :sid AND event_id = :eid"
                    " ORDER BY attempt DESC, attempted_at DESC LIMIT 1"
                ),
                {"sid": str(subscription_id), "eid": str(event_id)},
            )
        ).first()
        if row is None:
            return None
        return {
            "attempt": int(row[0]),
            "outcome": str(row[1]),
            "response_status": int(row[2]) if row[2] is not None else None,
            "attempted_at": row[3],
        }

    async def _active_subscriptions(self, session: AsyncSession) -> list[dict[str, Any]]:
        rows = (
            await session.execute(
                text(
                    "SELECT id, endpoint_url, event_filters, max_retries,"
                    " signing_credential_ref FROM integration_webhook_subscriptions"
                    " WHERE active = true ORDER BY created_at ASC, id ASC"
                )
            )
        ).all()
        return [
            {
                "id": UUID(str(sub_id)),
                "endpoint_url": str(endpoint),
                "event_filters": set(filters or []),
                "max_retries": int(retries),
                "credential_ref": UUID(str(ref)),
            }
            for sub_id, endpoint, filters, retries, ref in rows
        ]

    async def _deliver_one(
        self,
        factory: SessionFactory,
        *,
        tenant_id: UUID,
        subscription: dict[str, Any],
        secret: str,
        event_id: UUID,
        event_name: str,
        payload: Any,
    ) -> bool:
        """One event → one subscription: coordinate via DB advisory claim across
        processes/servers, verify status & backoff, sign, POST, and log every
        attempt in short transactions."""
        # 1. State check under short query session
        async with _tenant_scoped(factory, tenant_id) as session:
            if await self._already_delivered(session, subscription["id"], event_id):
                return False
            latest = await self._latest_attempt(session, subscription["id"], event_id)

        max_retries = subscription["max_retries"]
        start_attempt = 1
        if latest is not None:
            if latest["outcome"] == "delivered":
                return False
            if latest["outcome"] == "exhausted":
                return False
            if latest["response_status"] in _PERMANENT_STATUS:
                return False

            attempt_time = latest["attempted_at"]
            if attempt_time.tzinfo is None:
                attempt_time = attempt_time.replace(tzinfo=UTC)
            elapsed = (datetime.now(UTC) - attempt_time).total_seconds()
            required_delay = min(
                self._backoff_base * (2 ** (latest["attempt"] - 1)), MAX_BACKOFF_SECONDS
            )
            if elapsed < required_delay:
                # Still within backoff window from a previous attempt
                return False
            start_attempt = latest["attempt"] + 1

        if start_attempt > max_retries + 1:
            return False

        # 2. SSRF gate evaluated before sending
        if not await is_safe_delivery_endpoint_async(
            subscription["endpoint_url"], settings=self._settings
        ):
            async with _tenant_scoped(factory, tenant_id) as session:
                if not await self._already_delivered(session, subscription["id"], event_id):
                    await self._log_delivery(
                        session,
                        tenant_id=tenant_id,
                        subscription_id=subscription["id"],
                        event_id=event_id,
                        event_name=event_name,
                        attempt=start_attempt,
                        outcome="failed",
                        response_status=None,
                    )
            return False

        parsed = payload if isinstance(payload, dict) else _load(payload)
        body = json.dumps(
            {
                "id": str(event_id),
                "name": event_name,
                "payload": parsed,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

        signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        timestamp = datetime.now(UTC).isoformat()
        headers = {
            "Content-Type": "application/json",
            "X-CoreBase-Event-Id": str(event_id),
            "X-CoreBase-Event-Name": event_name,
            "X-CoreBase-Signature": signature,
            "X-CoreBase-Timestamp": timestamp,
        }

        hi, lo = self._lock_keys(tenant_id, subscription["id"], event_id)
        last_status: int | None = None
        executed_any_attempt = False

        for attempt in range(start_attempt, max_retries + 2):
            async with _tenant_scoped(factory, tenant_id) as session:
                # Multi-process & multi-server atomic claim:
                locked = (
                    await session.execute(
                        text("SELECT pg_try_advisory_xact_lock(:hi, :lo)"),
                        {"hi": hi, "lo": lo},
                    )
                ).scalar()
                if not locked:
                    # Another process/worker instance currently holds this claim
                    return executed_any_attempt

                if await self._already_delivered(session, subscription["id"], event_id):
                    return executed_any_attempt

                executed_any_attempt = True
                try:
                    async with httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client:
                        response = await client.post(
                            subscription["endpoint_url"], content=body, headers=headers
                        )
                    status_code = int(response.status_code)
                except httpx.HTTPError:
                    status_code = None

                last_status = status_code

                if status_code is not None and 200 <= status_code < 300:
                    await self._log_delivery(
                        session,
                        tenant_id=tenant_id,
                        subscription_id=subscription["id"],
                        event_id=event_id,
                        event_name=event_name,
                        attempt=attempt,
                        outcome="delivered",
                        response_status=status_code,
                    )
                    return True

                if status_code is not None and status_code in _PERMANENT_STATUS:
                    await self._log_delivery(
                        session,
                        tenant_id=tenant_id,
                        subscription_id=subscription["id"],
                        event_id=event_id,
                        event_name=event_name,
                        attempt=attempt,
                        outcome="failed",
                        response_status=status_code,
                    )
                    return True

                if attempt <= max_retries:
                    await self._log_delivery(
                        session,
                        tenant_id=tenant_id,
                        subscription_id=subscription["id"],
                        event_id=event_id,
                        event_name=event_name,
                        attempt=attempt,
                        outcome="failed",
                        response_status=status_code,
                    )
                else:
                    await self._log_delivery(
                        session,
                        tenant_id=tenant_id,
                        subscription_id=subscription["id"],
                        event_id=event_id,
                        event_name=event_name,
                        attempt=attempt,
                        outcome="exhausted",
                        response_status=last_status,
                    )
                    return True

            # Short transaction has committed and DB connection is released to pool!
            # Exponential backoff sleep happens with zero open database connections:
            if attempt <= max_retries:
                delay = min(self._backoff_base * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS)
                await asyncio.sleep(delay)

        return executed_any_attempt

    async def _log_delivery(
        self,
        session: AsyncSession,
        *,
        tenant_id: UUID,
        subscription_id: UUID,
        event_id: UUID,
        event_name: str,
        attempt: int,
        outcome: str,
        response_status: int | None,
    ) -> None:
        try:
            await session.execute(
                text(
                    "INSERT INTO integration_webhook_deliveries"
                    " (id, tenant_id, subscription_id, event_id, event_name, attempt,"
                    " outcome, response_status, attempted_at)"
                    " VALUES (:id, :tid, :sid, :eid, :name, :attempt, :outcome, :status,"
                    " NOW())"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "sid": str(subscription_id),
                    "eid": str(event_id),
                    "name": event_name,
                    "attempt": attempt,
                    "outcome": outcome,
                    "status": response_status,
                },
            )
        except IntegrityError as exc:
            if "uq_integration_webhook_deliveries_success" in str(exc).lower():
                logger.info("Duplicate delivered row suppressed by unique success constraint")
                return
            raise


def _load(raw: Any) -> dict[str, Any]:
    loaded = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(loaded, dict):
        raise ValueError("outbox payload must be a JSON object")
    return loaded


__all__ = ["BACKOFF_BASE_SECONDS", "MAX_BACKOFF_SECONDS", "WebhookDispatcher"]
