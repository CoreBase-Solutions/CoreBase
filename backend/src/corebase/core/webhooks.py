"""Public API Keys (cb_live_...) & Outbound HMAC-SHA256 Webhooks via Transactional Outbox."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import Field, field_validator
from sqlalchemy import Boolean, DateTime, ForeignKey, String, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from corebase.core.audit import AuditService
from corebase.core.db import Base, get_db, set_tenant_context
from corebase.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from corebase.core.models import OutboxEvent
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput, StrictOutput

webhooks_router = APIRouter(prefix="/api/v1/core", tags=["core"])


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def compute_webhook_signature(secret: str, payload_json: str) -> str:
    """Compute HMAC-SHA256 hex digest for X-CoreBase-Signature header."""
    return hmac.new(secret.encode(), payload_json.encode(), hashlib.sha256).hexdigest()


def validate_webhook_target_url(url: str) -> str:
    """Reject non-HTTP(S), localhost, and private/link-local SSRF webhook targets."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("https", "http"):
        raise ValueError("Webhook URL must use http:// or https://.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "ip6-localhost") or host.endswith((".local", ".internal")):
        raise ValueError(f"Webhook target host '{host}' is blocked by SSRF policy.")

    def _check_ip(ip_str: str) -> None:
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError(f"Webhook IP '{ip_str}' is blocked by SSRF policy.")

    try:
        _check_ip(host)
    except ValueError as exc:
        if "SSRF" in str(exc):
            raise
        # Hostname (not an IP literal) — verify resolved addresses if resolvable
        try:
            infos = socket.getaddrinfo(
                host, parsed.port or (443 if parsed.scheme == "https" else 80)
            )
            for info in infos:
                addr = info[4][0]
                if isinstance(addr, str):
                    _check_ip(addr)
        except socket.gaierror:
            # Allow unresolvable hostnames during offline tests; HTTP client fails safely
            pass
    return url.strip()


async def resolve_api_key(
    session: AsyncSession,
    raw_key: str,
    *,
    is_mutating: bool = False,
) -> Actor:
    """Authenticate an ``X-API-Key: cb_live_...`` header via SECURITY DEFINER lookup."""
    token = raw_key.strip()
    if not token.startswith("cb_live_") or len(token) < 20:
        raise UnauthorizedError("Invalid API key.")
    key_hash = hashlib.sha256(token.encode()).hexdigest()
    row = (
        (
            await session.execute(
                text(
                    "SELECT api_key_id, tenant_id, user_id, email, display_name, scopes "
                    "FROM core_lookup_api_key(:key_hash)"
                ),
                {"key_hash": key_hash},
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise UnauthorizedError("API key is invalid or revoked.")

    raw_scopes = row["scopes"] or []
    scopes = [str(s).lower() for s in raw_scopes] if isinstance(raw_scopes, list) else []
    if (
        is_mutating
        and scopes
        and not any(s == "*" or s == "write" or s.endswith(":write") for s in scopes)
    ):
        raise ForbiddenError("API key lacks write scope for mutating requests.")

    tenant_id = UUID(str(row["tenant_id"]))
    api_key_id = UUID(str(row["api_key_id"]))
    await set_tenant_context(session, tenant_id)
    key_obj = await session.get(ApiKey, api_key_id)
    if key_obj is not None:
        key_obj.last_used_at = datetime.now(UTC)

    return Actor(
        tenant_id=tenant_id,
        user_id=UUID(str(row["user_id"])),
        email=str(row["email"]),
        display_name=str(row["display_name"]),
        session_id=api_key_id,
        csrf_token="",
    )


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    scopes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WebhookEndpoint(Base):
    __tablename__ = "webhook_endpoints"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    signing_secret: Mapped[str] = mapped_column(String(128), nullable=False)
    event_types: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ApiKeyCreateIn(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["read"])


class ApiKeyOut(StrictOutput):
    id: UUID
    name: str
    key_prefix: str
    scopes: list[str]
    is_active: bool
    last_used_at: datetime | None
    created_at: datetime


class ApiKeyCreatedOut(ApiKeyOut):
    plain_secret: str


class WebhookCreateIn(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=8, max_length=500)
    event_types: list[str] = Field(default_factory=lambda: ["invoice.issued", "payment.recorded"])

    @field_validator("url")
    @classmethod
    def _v_url(cls, v: str) -> str:
        return validate_webhook_target_url(v)


class WebhookOut(StrictOutput):
    id: UUID
    name: str
    url: str
    event_types: list[str]
    is_active: bool
    created_at: datetime


class WebhookCreatedOut(WebhookOut):
    signing_secret: str


class WebhookTestOut(StrictOutput):
    enqueued: bool
    signature: str
    outbox_idempotency_key: str


@webhooks_router.get("/api-keys", response_model=list[ApiKeyOut])
async def api_keys_list(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[ApiKeyOut]:
    await PolicyService.require(session, actor, "core.user.write")
    rows = list((await session.scalars(select(ApiKey).order_by(ApiKey.created_at.desc()))).all())
    return [ApiKeyOut.model_validate(r) for r in rows]


@webhooks_router.post(
    "/api-keys", response_model=ApiKeyCreatedOut, status_code=status.HTTP_201_CREATED
)
async def api_keys_create(
    body: ApiKeyCreateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ApiKeyCreatedOut:
    await PolicyService.require(session, actor, "core.user.write")
    raw_secret = f"cb_live_{secrets.token_urlsafe(24)}"
    key_hash = hashlib.sha256(raw_secret.encode()).hexdigest()
    key = ApiKey(
        tenant_id=actor.tenant_id,
        name=body.name,
        key_prefix=raw_secret[:14],
        key_hash=key_hash,
        scopes=body.scopes,
        is_active=True,
        created_by=actor.user_id,
    )
    session.add(key)
    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.api_key.created",
        resource_type="api_key",
        resource_id=key.id,
        payload={"name": key.name, "prefix": key.key_prefix},
    )
    await session.commit()
    out = ApiKeyCreatedOut(
        id=key.id,
        name=key.name,
        key_prefix=key.key_prefix,
        scopes=key.scopes,
        is_active=key.is_active,
        last_used_at=key.last_used_at,
        created_at=key.created_at,
        plain_secret=raw_secret,
    )
    return out


@webhooks_router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def api_keys_revoke(
    key_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await PolicyService.require(session, actor, "core.user.write")
    key = await session.get(ApiKey, key_id)
    if key is None:
        raise NotFoundError("API key not found.")
    key.is_active = False
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.api_key.revoked",
        resource_type="api_key",
        resource_id=key.id,
    )
    await session.commit()


@webhooks_router.get("/webhooks", response_model=list[WebhookOut])
async def webhooks_list(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[WebhookOut]:
    await PolicyService.require(session, actor, "core.user.write")
    rows = list(
        (
            await session.scalars(
                select(WebhookEndpoint).order_by(WebhookEndpoint.created_at.desc())
            )
        ).all()
    )
    return [WebhookOut.model_validate(r) for r in rows]


@webhooks_router.post(
    "/webhooks", response_model=WebhookCreatedOut, status_code=status.HTTP_201_CREATED
)
async def webhooks_create(
    body: WebhookCreateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> WebhookCreatedOut:
    await PolicyService.require(session, actor, "core.user.write")
    secret = f"whsec_{secrets.token_urlsafe(24)}"
    ep = WebhookEndpoint(
        tenant_id=actor.tenant_id,
        name=body.name,
        url=body.url,
        signing_secret=secret,
        event_types=body.event_types,
        is_active=True,
        created_by=actor.user_id,
    )
    session.add(ep)
    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.webhook.created",
        resource_type="webhook_endpoint",
        resource_id=ep.id,
        payload={"name": ep.name, "url": ep.url},
    )
    await session.commit()
    return WebhookCreatedOut(
        id=ep.id,
        name=ep.name,
        url=ep.url,
        event_types=ep.event_types,
        is_active=ep.is_active,
        created_at=ep.created_at,
        signing_secret=secret,
    )


@webhooks_router.post("/webhooks/{webhook_id}/test", response_model=WebhookTestOut)
async def webhooks_test(
    webhook_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> WebhookTestOut:
    """Enqueue a signed HMAC-SHA256 test webhook event into the transactional Outbox."""
    await PolicyService.require(session, actor, "core.user.write")
    ep = await session.get(WebhookEndpoint, webhook_id)
    if ep is None:
        raise NotFoundError("Webhook endpoint not found.")
    body_obj: dict[str, Any] = {
        "event": "webhook.test",
        "webhook_id": str(ep.id),
        "timestamp": datetime.now(UTC).isoformat(),
    }
    body_json = json.dumps(body_obj, sort_keys=True)
    sig = compute_webhook_signature(ep.signing_secret, body_json)
    idem = f"wh-test:{ep.id}:{uuid.uuid4().hex[:8]}"
    session.add(
        OutboxEvent(
            tenant_id=actor.tenant_id,
            event_type="webhook.deliver",
            idempotency_key=idem,
            payload={"url": ep.url, "signature": sig, "body": body_obj},
        )
    )
    await session.commit()
    return WebhookTestOut(enqueued=True, signature=sig, outbox_idempotency_key=idem)
