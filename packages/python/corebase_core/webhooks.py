"""Webhook subscription registry — §18.2 Integration platform v1 (Phase 6).

§30's Inventory + Integration row delivers "webhooks + first connector port
implementation + credential vault" with the exit criterion "external webhook
consumer passes delivery/retry/signature tests". This module is the
TENANT-FACING REGISTRY half: subscriptions are declared, authorized, and
audited here (Platform Core — a tenant configuration surface like modules/
settings); the network delivery half is NOT here — INV-11 bans network
clients from core, so the HTTP transport lives in the module-tier
``corebase_integration_runtime`` package and consumes the registry through
its RLS-scoped tenant sessions (§56 worker posture).

Contract (§18.2 + Phase 0 integration contracts):
- tenant-registered HTTPS endpoints; event-name filters over the outbox
  plane (§17.4); HMAC-SHA256 signing key stored as a VAULT REFERENCE
  (``corebase_core.integration_vault``) — plaintext never lands in this
  table; retry policy declared per subscription; active flag for rotation;
- the secret is returned to the caller EXACTLY ONCE at creation (the
  display secret — the industry-standard webhook pattern; afterwards only
  the vault reference exists server-side);
- event filters are validated against the tenant's DECLARED event names
  (module manifests are the event vocabulary — no unknown events can be
  subscribed, and the cross-module POSTURE stays open: filters name
  vocabulary, never sibling-module internals);
- lifecycle state is data on the row (active flag): deliveries consult
  active subscriptions only; deactivation is instant and audited.
"""

from __future__ import annotations

import secrets
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditService
from .policy import PolicyService

WEBHOOK_READ = "corebase.integration.webhook.read"
WEBHOOK_MANAGE = "corebase.integration.webhook.manage"

_MAX_ENDPOINT = 500
_MAX_FILTERS = 20

_ENDPOINT_SCHEMES = ("https://",)


#: Hostnames/prefixes that can NEVER be registered, in any mode: cloud
#: metadata and link-local sinks (SSRF posture — §14 of the recovery).
class WebhookError(ValueError):
    """A webhook subscription request violates the Integration v1 contract."""


class WebhookNotFoundError(WebhookError):
    """Referenced subscription is invisible in this tenant (no cross-tenant
    oracle — same anti-oracle doctrine as every module service)."""


def _check_endpoint(url: str) -> str:
    """Endpoint URL policy — ONE canonical primitive (§18.2 SSRF posture).

    Delegates to :mod:`corebase_core.endpoint_security` (real URL parsing,
    canonical IP-literal validation, unconditional metadata refusal,
    delivery-time DNS revalidation). The same policy is enforced by the
    dispatcher immediately before every network side effect — registration
    alone cannot stop DNS rebinding. Loopback HTTP stays admitted only
    behind ``webhook_allow_private_networks``; metadata is refused in
    EVERY mode.
    """
    from .endpoint_security import EndpointSecurityError, inspect_endpoint
    from .settings import get_settings

    try:
        return inspect_endpoint(url, settings=get_settings())
    except EndpointSecurityError as exc:
        # The registry's error contract: policy violations surface as
        # WebhookError (the API mapper turns it into 409/422 per surface).
        raise WebhookError(str(exc)) from exc


def _check_filters(event_filters: list[str]) -> list[str]:
    if not event_filters:
        raise WebhookError("at least one event filter is required")
    if len(event_filters) > _MAX_FILTERS:
        raise WebhookError(f"at most {_MAX_FILTERS} event filters are allowed")
    cleaned: list[str] = []
    for f in event_filters:
        if not isinstance(f, str) or not f.strip():
            raise WebhookError("event filters must be non-empty strings")
        f = f.strip()
        if len(f) > 200:
            raise WebhookError("event filter exceeds 200 characters")
        if f not in cleaned:
            cleaned.append(f)
    return cleaned


async def _require_declared_events(session: AsyncSession, filters: list[str]) -> None:
    """Every filter must be a DECLARED event name (module manifests are the
    machine-checkable event vocabulary). Undeclared filters are refused —
    subscribing to an event no module declares is a configuration error,
    not a silent future-delivery promise."""
    declared_rows = (
        await session.execute(
            text(
                "SELECT manifest FROM modules WHERE state IN"
                " ('registered', 'available', 'installed', 'enabled', 'disabled')"
            )
        )
    ).all()
    declared: set[str] = set()
    for (manifest,) in declared_rows:
        if isinstance(manifest, dict):
            events = manifest.get("contributes", {}).get("events", {}).get("emits", [])
            declared.update(str(e) for e in events)
    unknown = sorted(set(filters) - declared)
    if unknown:
        raise WebhookError(f"undeclared event filter(s): {unknown}")


class WebhookService:
    """Tenant-scoped webhook subscription registry (Platform Core surface)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _new_vaulted_secret(self, *, tenant_id: UUID) -> tuple[str, UUID]:
        """Generate the signing secret and store it in the vault (envelope-
        encrypted); returns (plaintext, vault_reference) — the plaintext is
        surfaced to the caller exactly once, the reference is what the
        subscription row keeps."""
        from .integration_vault import VaultKeyError, put_secret, vault_key_bytes
        from .settings import get_settings

        try:
            key = vault_key_bytes(get_settings())
        except VaultKeyError as exc:
            raise WebhookError(f"vault key is not configured: {exc}") from exc
        signing_secret = secrets.token_hex(32)
        vault_ref = await put_secret(
            self._session,
            tenant_id=tenant_id,
            secret=signing_secret,
            key=key,
        )
        return signing_secret, vault_ref

    async def create_subscription(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        endpoint_url: str,
        event_filters: list[str],
        max_retries: int = 5,
    ) -> dict[str, Any]:
        """Register a subscription; generate + vault the signing secret.

        Returns the subscription projection INCLUDING the one-time display
        secret. The secret is stored only as a vault reference; it can never
        be read back through this API.
        """
        policy.require(WEBHOOK_MANAGE)
        endpoint_url = _check_endpoint(endpoint_url)
        filters = _check_filters(event_filters)
        if not 0 <= max_retries <= 20:
            raise WebhookError("max_retries must be within 0..20")
        await _require_declared_events(self._session, filters)

        # 32 bytes of CSPRNG entropy → 64 hex chars (§18.2 signing secret);
        # stored ENVELOPE-ENCRYPTED, surfaced exactly once below.
        signing_secret, vault_ref = await self._new_vaulted_secret(tenant_id=tenant_id)
        subscription_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO integration_webhook_subscriptions"
                " (id, tenant_id, endpoint_url, event_filters, signing_credential_ref,"
                " max_retries, active, created_at)"
                " VALUES (:id, :tid, :url, CAST(:filters AS jsonb), :ref, :retries,"
                " true, NOW())"
            ),
            {
                "id": str(subscription_id),
                "tid": str(tenant_id),
                "url": endpoint_url,
                "filters": _dump_json(filters),
                "ref": str(vault_ref),
                "retries": max_retries,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.integration.webhook_registered",
            resource_type="webhook_subscription",
            resource_id=str(subscription_id),
            context={"event_filters": _dump_json(filters), "max_retries": str(max_retries)},
        )
        row = await self.get_subscription(subscription_id)
        assert row is not None
        row["signing_secret_once"] = signing_secret
        return row

    async def get_subscription(self, subscription_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(
                    "SELECT id, endpoint_url, event_filters, max_retries, active, created_at"
                    " FROM integration_webhook_subscriptions WHERE id = :sid"
                ),
                {"sid": str(subscription_id)},
            )
        ).first()
        if row is None:
            return None
        return _row_to_dict(row)

    async def list_subscriptions(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, endpoint_url, event_filters, max_retries, active, created_at"
                    " FROM integration_webhook_subscriptions"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": limit, "offset": offset},
            )
        ).all()
        return [_row_to_dict(r) for r in rows]

    async def delete_subscription(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        subscription_id: UUID,
    ) -> None:
        """Deactivate a subscription (active=false) — delivery stops
        immediately; the row and its delivery log remain (§18.2 replay from
        log). Deletion of the ROW itself is not offered: the delivery log's
        provenance must survive (INV-18 spirit for the delivery record)."""
        policy.require(WEBHOOK_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE integration_webhook_subscriptions SET active = false"
                " WHERE id = :sid AND active = true"
            ),
            {"sid": str(subscription_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT active FROM integration_webhook_subscriptions WHERE id = :sid"),
                    {"sid": str(subscription_id)},
                )
            ).first()
            if existing is None:
                raise WebhookNotFoundError("webhook subscription not found")
            raise WebhookError("webhook subscription is already inactive")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.integration.webhook_deactivated",
            resource_type="webhook_subscription",
            resource_id=str(subscription_id),
        )

    async def rotate_secret(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        subscription_id: UUID,
    ) -> str:
        """Rotate the signing secret (§18.2 secret rotation): new CSPRNG
        secret replaces the vault reference; returned exactly once."""
        policy.require(WEBHOOK_MANAGE)
        row = (
            await self._session.execute(
                text("SELECT active FROM integration_webhook_subscriptions WHERE id = :sid"),
                {"sid": str(subscription_id)},
            )
        ).first()
        if row is None:
            raise WebhookNotFoundError("webhook subscription not found")
        if not bool(row[0]):
            # Rotating a secret for an INACTIVE subscription is a state
            # conflict (409): re-activate first, then rotate.
            raise WebhookError("webhook subscription is inactive")
        signing_secret, vault_ref = await self._new_vaulted_secret(tenant_id=tenant_id)
        result = await self._session.execute(
            text(
                "UPDATE integration_webhook_subscriptions"
                " SET signing_credential_ref = :ref WHERE id = :sid"
            ),
            {"ref": str(vault_ref), "sid": str(subscription_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise WebhookNotFoundError("webhook subscription not found")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.integration.webhook_secret_rotated",
            resource_type="webhook_subscription",
            resource_id=str(subscription_id),
        )
        return signing_secret

    async def list_deliveries(
        self, subscription_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> list[dict[str, Any]]:
        """Delivery log (§18.2: the delivery log enables replay)."""
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, event_id, event_name, attempt, outcome, response_status,"
                    " attempted_at FROM integration_webhook_deliveries"
                    " WHERE subscription_id = :sid"
                    " ORDER BY attempted_at ASC, attempt ASC, id ASC"
                    " LIMIT :limit OFFSET :offset"
                ),
                {"sid": str(subscription_id), "limit": limit, "offset": offset},
            )
        ).all()
        return [
            {
                "id": str(r[0]),
                "event_id": str(r[1]),
                "event_name": str(r[2]),
                "attempt": int(r[3]),
                "outcome": str(r[4]),
                "response_status": int(r[5]) if r[5] is not None else None,
                "attempted_at": str(r[6]),
            }
            for r in rows
        ]


def _dump_json(data: Any) -> str:
    import json

    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def _row_to_dict(row: Any) -> dict[str, Any]:
    return {
        "id": str(row[0]),
        "endpoint_url": str(row[1]),
        "event_filters": list(row[2] or []),
        "max_retries": int(row[3]),
        "active": bool(row[4]),
        "created_at": str(row[5]),
    }


__all__ = [
    "WEBHOOK_MANAGE",
    "WEBHOOK_READ",
    "WebhookError",
    "WebhookNotFoundError",
    "WebhookService",
]
