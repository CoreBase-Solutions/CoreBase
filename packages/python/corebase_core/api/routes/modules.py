"""Module registry & lifecycle routes — Exit Gate 2 API surface (§8, INV-13).

Every lifecycle action (register/available/install/enable/disable) and every
consent act (grant/revoke) is authorization-checked through PolicyService
and audited via ``ModuleRegistry`` — nothing in the lifecycle auto-grants
anything to any user (§32). This router exposes the primitive; the reference
module E2E (Exit Gate 2) drives exactly this surface.

Error semantics: authorization denials map to 403; lifecycle/state conflicts
map to 409; invalid manifests map to 422 — never conflated.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from ...audit import AuditService
from ...db import tenant_session
from ...modules import LifecycleError, ModuleRecord, ModuleRegistry
from ...policy import PolicyService
from ...settings import get_settings
from ..pagination import Page
from ..security import SecurityContext, get_security_context, require_permission

router = APIRouter(prefix="/modules", tags=["modules"])


class ModuleOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    version: str
    tier: str
    state: str
    consented_permissions: list[str]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manifest: dict[str, Any]


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    module: str = Field(min_length=1, max_length=200)
    permissions: list[str] = Field(min_length=1)


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    module: str = Field(min_length=1, max_length=200)


def _out(rec: ModuleRecord) -> ModuleOut:
    return ModuleOut(
        id=str(rec.id),
        name=rec.name,
        version=rec.version,
        tier=rec.tier,
        state=rec.state,
        consented_permissions=rec.consented_permissions,
    )


def _actor(ctx: SecurityContext) -> dict[str, str]:
    return {"type": "user", "id": str(ctx.user_id)}


@router.get("", response_model=list[ModuleOut])
async def list_modules(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.modules.read"))],
    page: Annotated[Page, Depends(Page)],
) -> list[ModuleOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, name, version, tier, state, consented_permissions"
                    " FROM modules ORDER BY name ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": page.limit, "offset": page.offset},
            )
        ).all()
    return [
        ModuleOut(
            id=str(r[0]),
            name=str(r[1]),
            version=str(r[2]),
            tier=str(r[3]),
            state=str(r[4]),
            consented_permissions=list(r[5] or []),
        )
        for r in rows
    ]


@router.post("/register", response_model=ModuleOut, status_code=status.HTTP_201_CREATED)
async def register_module(
    body: RegisterRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[
        PolicyService, Depends(require_permission("corebase.modules.lifecycle.manage"))
    ],
) -> ModuleOut:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            rec = await ModuleRegistry(session).register(
                tenant_id=ctx.tenant_id,
                manifest=body.manifest,
                audit=AuditService(session),
                actor=_actor(ctx),
            )
    except LifecycleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except IntegrityError as exc:  # duplicate (tenant_id, name) — fail loudly, 409
        raise HTTPException(
            status.HTTP_409_CONFLICT, "module already registered for tenant"
        ) from exc
    return _out(rec)


@router.post("/available", response_model=ModuleOut)
async def make_available(
    body: ActionRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[
        PolicyService, Depends(require_permission("corebase.modules.lifecycle.manage"))
    ],
) -> ModuleOut:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            await ModuleRegistry(session).make_available(
                ctx.tenant_id,
                body.module,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
            )
            rec = await ModuleRegistry(session).get(ctx.tenant_id, body.module)
            assert rec is not None
    except LifecycleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except PermissionError as exc:
        # Authorization denial maps to 403 — never a lifecycle conflict (F-11).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    return _out(rec)


@router.post("/install", response_model=ModuleOut)
async def install_module(
    body: ActionRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[
        PolicyService, Depends(require_permission("corebase.modules.lifecycle.manage"))
    ],
) -> ModuleOut:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            await ModuleRegistry(session).install(
                ctx.tenant_id,
                body.module,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
            )
            rec = await ModuleRegistry(session).get(ctx.tenant_id, body.module)
            assert rec is not None
    except LifecycleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except PermissionError as exc:
        # Authorization denial maps to 403 — never a lifecycle conflict (F-11).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    return _out(rec)


@router.post("/enable", response_model=ModuleOut)
async def enable_module(
    body: ActionRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[
        PolicyService, Depends(require_permission("corebase.modules.lifecycle.manage"))
    ],
) -> ModuleOut:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            await ModuleRegistry(session).enable(
                ctx.tenant_id,
                body.module,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
            )
            rec = await ModuleRegistry(session).get(ctx.tenant_id, body.module)
            assert rec is not None
    except LifecycleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except PermissionError as exc:
        # Authorization denial maps to 403 — never a lifecycle conflict (F-11).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    return _out(rec)


@router.post("/disable", response_model=ModuleOut)
async def disable_module(
    body: ActionRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[
        PolicyService, Depends(require_permission("corebase.modules.lifecycle.manage"))
    ],
) -> ModuleOut:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            await ModuleRegistry(session).disable(
                ctx.tenant_id,
                body.module,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
            )
            rec = await ModuleRegistry(session).get(ctx.tenant_id, body.module)
            assert rec is not None
    except LifecycleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except PermissionError as exc:
        # Authorization denial maps to 403 — never a lifecycle conflict (F-11).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    return _out(rec)


@router.post("/consent/grant", response_model=ModuleOut)
async def grant_consent(
    body: ConsentRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.modules.consent.grant"))],
) -> ModuleOut:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            merged = await ModuleRegistry(session).grant_consent(
                ctx.tenant_id,
                body.module,
                body.permissions,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
            )
            rec = await ModuleRegistry(session).get(ctx.tenant_id, body.module)
            assert rec is not None
            rec.consented_permissions = merged
    except LifecycleError as exc:
        # e.g. consent of permissions not declared in the manifest → state
        # conflict; authorization denial maps to 403 below (F-11).
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    return _out(rec)


@router.post("/consent/revoke", response_model=ModuleOut)
async def revoke_consent(
    body: ConsentRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.modules.consent.grant"))],
) -> ModuleOut:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            merged = await ModuleRegistry(session).revoke_consent(
                ctx.tenant_id,
                body.module,
                body.permissions,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
            )
            rec = await ModuleRegistry(session).get(ctx.tenant_id, body.module)
            assert rec is not None
            rec.consented_permissions = merged
    except LifecycleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except PermissionError as exc:
        # Authorization denial maps to 403 — never a lifecycle conflict (F-11).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    return _out(rec)


__all__ = ["router"]
