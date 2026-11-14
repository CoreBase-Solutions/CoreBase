"""Storage objects + tenant settings/feature flags routes (§58, §30).

Storage: object ids are server-generated UUIDs; the tenant scope comes from
the trusted session context — never client paths (no traversal surface).
Authorization through PolicyService: policy denial maps to 403 via the
shared PermissionError problem handler (never 500); lifecycle/storage errors
map to 4xx. Binary bodies arrive as raw bytes; metadata JSON responses.

Settings: tenant-scoped JSONB key/values plus the constrained feature-flag
view. Reads require ``corebase.settings.read``; writes require
``corebase.settings.manage``. Unknown keys return defaults; cross-tenant
reads are impossible (RLS). Value contract (V-01): any JSON value class
round-trips; oversized values are rejected 413; malformed/legacy stored data
fails safe to the default instead of 500.
"""

import json
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from ...db import tenant_session
from ...feature_settings import (
    MAX_SETTING_VALUE_BYTES,
    SettingsService,
    SettingsServiceError,
)
from ...policy import PolicyService
from ...settings import get_settings
from ...storage import LocalStorage, StorageError
from ..security import (
    SecurityContext,
    get_policy,
    get_security_context,
    require_permission,
)

router = APIRouter(tags=["storage", "settings"])


# --------------------------------------------------------------------------
# Storage
# --------------------------------------------------------------------------


@router.post(
    "/storage/objects",
    status_code=status.HTTP_201_CREATED,
    response_model=dict[str, str],
)
async def upload_object(
    request: Request,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> dict[str, str]:
    settings = get_settings()
    body = await request.body()
    if not body:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "empty object body")
    if len(body) > 16 * 1024 * 1024:  # Phase 1 guard: 16 MiB
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "object too large")
    storage = LocalStorage(settings.storage_local_root)
    try:
        object_id = await storage.put(tenant_id=ctx.tenant_id, content=body, policy=policy)
    except StorageError as exc:  # pragma: no cover - policy denial raises PermissionError
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return {"object_id": object_id}


@router.get("/storage/objects/{object_id}")
async def download_object(
    object_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> Response:
    settings = get_settings()
    storage = LocalStorage(settings.storage_local_root)
    try:
        content = await storage.get(
            tenant_id=ctx.tenant_id, object_id=str(object_id), policy=policy
        )
    except StorageError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "object not found") from exc
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{object_id}"'},
    )


@router.delete("/storage/objects/{object_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_object(
    object_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> None:
    settings = get_settings()
    storage = LocalStorage(settings.storage_local_root)
    try:
        await storage.delete(tenant_id=ctx.tenant_id, object_id=str(object_id), policy=policy)
    except StorageError as exc:
        # Invalid object reference; policy denial surfaces as 403 via the
        # shared PermissionError problem handler (never 500).
        raise HTTPException(status.HTTP_404_NOT_FOUND, "object not found") from exc


# --------------------------------------------------------------------------
# Settings / feature flags
# --------------------------------------------------------------------------


class SettingPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=200)
    value: Any


class FlagPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    note: str | None = Field(default=None, max_length=500)


@router.get("/settings/{key}", response_model=dict[str, Any])
async def get_setting(
    key: str,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.settings.read"))],
) -> dict[str, Any]:
    """Read one tenant setting. Tenant-scoped settings may carry sensitive
    configuration, so reads require explicit read authority (not merely a
    session) — writes still require ``corebase.settings.manage``."""
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        value = await SettingsService(session).get(tenant_id=ctx.tenant_id, key=key)
    return {"key": key, "value": value}


@router.put("/settings/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def put_setting(
    key: str,
    body: SettingPut,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.settings.manage"))],
) -> None:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            await SettingsService(session).set(tenant_id=ctx.tenant_id, key=key, value=body.value)
    except SettingsServiceError as exc:
        # H-05 size bound (and any value-contract violation): a clean 4xx at
        # the earliest trusted boundary — never a 500 from the driver.
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(exc)) from exc


@router.put("/settings-raw/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def put_setting_raw(
    key: str,
    request: Request,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.settings.manage"))],
) -> None:
    """Raw-body variant of the settings write (TQ-3: scalar round-trips).

    ``PUT /settings/{key}`` rejects a bare JSON scalar because ``SettingPut``
    requires the ``{"key": ..., "value": ...}`` envelope. This variant takes
    the value from the raw JSON body so clients can store any single JSON
    value — including scalars — through the same service, permission, and
    size-bound contract."""
    body = await request.body()
    if not body:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "empty body")
    # Same early size bound as the envelope route (H-05): reject before the
    # value ever reaches the database layer.
    if len(body) > MAX_SETTING_VALUE_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "setting value too large")
    try:
        value = json.loads(body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid JSON body") from exc
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        await SettingsService(session).set(tenant_id=ctx.tenant_id, key=key, value=value)


@router.put("/flags/{flag}", status_code=status.HTTP_204_NO_CONTENT)
async def put_flag(
    flag: str,
    body: FlagPut,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.settings.manage"))],
) -> None:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            await SettingsService(session).set_flag(
                tenant_id=ctx.tenant_id, flag=flag, enabled=body.enabled, note=body.note
            )
    except SettingsServiceError as exc:  # pragma: no cover - defensive symmetry
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(exc)) from exc


@router.get("/flags/{flag}", response_model=dict[str, Any])
async def get_flag(
    flag: str,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.settings.read"))],
) -> dict[str, Any]:
    """Read one feature flag (explicit read authority — see get_setting)."""
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        enabled = await SettingsService(session).is_enabled(tenant_id=ctx.tenant_id, flag=flag)
    return {"flag": flag, "enabled": enabled}


__all__ = ["router"]
