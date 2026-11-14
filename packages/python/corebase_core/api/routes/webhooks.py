"""Webhook subscription HTTP API — §18.2 Integration platform v1 (Phase 6).

Same conventions as every Phase 1 route family: session auth through the ONE
``get_security_context`` (tenant is server-derived — client-supplied tenant
authority is structurally impossible), PolicyService choke point via
``require_permission``, closed ``extra="forbid"`` schemas (no mass
assignment, no authority fields), bounded pagination, controlled error
mapping (404/409/422; never a 500 for domain errors).

The one-time signing secret is returned ONLY in the 201 create body and the
rotation response — it is never stored in plaintext and never returned again
afterwards.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...audit import AuditService
from ...db import tenant_session
from ...policy import PolicyService
from ...settings import get_settings
from ...webhooks import (
    WEBHOOK_MANAGE,
    WEBHOOK_READ,
    WebhookError,
    WebhookNotFoundError,
    WebhookService,
    _check_endpoint,
)
from ..pagination import Page
from ..security import SecurityContext, get_security_context, require_permission

router = APIRouter(prefix="/integration/webhooks", tags=["integration"])


def _map_error(exc: WebhookError) -> HTTPException:
    if isinstance(exc, WebhookNotFoundError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


class SubscriptionCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    endpoint_url: str = Field(min_length=8, max_length=500)
    event_filters: list[str] = Field(min_length=1, max_length=20)
    max_retries: int = Field(default=5, ge=0, le=20)

    @model_validator(mode="after")
    def _endpoint_policy(self) -> SubscriptionCreateBody:
        """Endpoint URL policy at the schema boundary (→ 422): https-only
        by default, loopback HTTP only behind the SSRF flag, metadata sinks
        refused in every mode. The service re-applies the same policy
        (defense in depth)."""
        try:
            _check_endpoint(self.endpoint_url)
        except WebhookError as exc:
            raise ValueError(str(exc)) from exc
        return self


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    endpoint_url: str
    event_filters: list[str]
    max_retries: int
    active: bool
    created_at: str


class SubscriptionCreatedOut(SubscriptionOut):
    model_config = ConfigDict(extra="forbid")

    #: One-time display secret (§18.2 pattern) — NEVER persisted in plaintext,
    #: NEVER returned again after this response.
    signing_secret_once: str


class TransitionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SecretRotatedOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    signing_secret_once: str


class DeliveryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    event_id: str
    event_name: str
    attempt: int
    outcome: str
    response_status: int | None
    attempted_at: str


@router.post("", response_model=SubscriptionCreatedOut, status_code=status.HTTP_201_CREATED)
async def register_subscription(
    body: SubscriptionCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(WEBHOOK_MANAGE))],
) -> SubscriptionCreatedOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = WebhookService(session)
        try:
            row = await service.create_subscription(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                endpoint_url=body.endpoint_url,
                event_filters=body.event_filters,
                max_retries=body.max_retries,
            )
        except WebhookError as exc:
            raise _map_error(exc) from exc
    return SubscriptionCreatedOut(**row)


@router.get("", response_model=list[SubscriptionOut])
async def list_subscriptions(
    ctx: Annotated[SecurityContext, Depends(require_permission(WEBHOOK_READ))],
    page: Annotated[Page, Depends(Page)],
) -> list[SubscriptionOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await WebhookService(session).list_subscriptions(
            limit=page.limit, offset=page.offset
        )
    return [SubscriptionOut(**r) for r in rows]


@router.get("/{subscription_id}", response_model=SubscriptionOut)
async def get_subscription(
    subscription_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(WEBHOOK_READ))],
) -> SubscriptionOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await WebhookService(session).get_subscription(subscription_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "webhook subscription not found")
    return SubscriptionOut(**row)


@router.post("/{subscription_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_subscription(
    subscription_id: UUID,
    body: TransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(WEBHOOK_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await WebhookService(session).delete_subscription(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                subscription_id=subscription_id,
            )
        except WebhookNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except WebhookError as exc:
            raise _map_error(exc) from exc


@router.post("/{subscription_id}/rotate-secret", response_model=SecretRotatedOut)
async def rotate_subscription_secret(
    subscription_id: UUID,
    body: TransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(WEBHOOK_MANAGE))],
) -> SecretRotatedOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = WebhookService(session)
        try:
            secret = await service.rotate_secret(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                subscription_id=subscription_id,
            )
        except WebhookNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except WebhookError as exc:
            raise _map_error(exc) from exc
    return SecretRotatedOut(id=str(subscription_id), signing_secret_once=secret)


@router.get("/{subscription_id}/deliveries", response_model=list[DeliveryOut])
async def list_subscription_deliveries(
    subscription_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(WEBHOOK_READ))],
    page: Annotated[Page, Depends(Page)],
) -> list[DeliveryOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        service = WebhookService(session)
        row = await service.get_subscription(subscription_id)
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "webhook subscription not found")
        rows = await service.list_deliveries(subscription_id, limit=page.limit, offset=page.offset)
    return [DeliveryOut(**r) for r in rows]


__all__ = ["router"]
