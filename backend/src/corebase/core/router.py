"""Core FastAPI routes and authentication/CSRF dependencies."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core import auth_service, org_service
from corebase.core.config import get_settings
from corebase.core.db import get_db, set_tenant_context
from corebase.core.errors import ForbiddenError
from corebase.core.licensing import current_license
from corebase.core.metrics import render_prometheus_metrics
from corebase.core.models import User
from corebase.core.policy import Actor, PolicyService
from corebase.core.schemas import (
    BranchCreate,
    BranchOut,
    CompanyCreate,
    CompanyOut,
    CompanyUpdate,
    HealthResponse,
    LoginRequest,
    MeResponse,
    MfaCodeRequest,
    MfaSetupOut,
    PaginatedResponse,
    PartyCreate,
    PartyOut,
    PartyUpdate,
    PasswordResetConfirmRequest,
    PasswordResetInitRequest,
    SessionOut,
)
from corebase.core.security import constant_time_equals

router = APIRouter(prefix="/api/v1")

MUTATING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})


async def get_current_actor(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Actor:
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name, "")
    if not raw_token:
        api_key = request.headers.get("X-API-Key", "").strip()
        if api_key:
            from corebase.core.webhooks import resolve_api_key

            return await resolve_api_key(
                session,
                api_key,
                is_mutating=(request.method in MUTATING_METHODS),
            )
    actor = await auth_service.resolve_session(session, raw_token)
    if request.method in MUTATING_METHODS:
        header_csrf = request.headers.get("X-CSRF-Token", "")
        if not actor.csrf_token or not constant_time_equals(header_csrf, actor.csrf_token):
            raise ForbiddenError("Missing or invalid CSRF token.")
    return actor


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    return HealthResponse(env=get_settings().env)


@router.get("/ready", response_model=HealthResponse, tags=["system"])
async def ready(session: AsyncSession = Depends(get_db)) -> HealthResponse:
    await session.execute(text("SELECT 1"))
    return HealthResponse(env=get_settings().env)


@router.get("/metrics", tags=["system"], response_class=PlainTextResponse)
async def prometheus_metrics(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PlainTextResponse:
    await PolicyService.require(session, actor, "core.module.manage")
    lic = current_license()
    body = render_prometheus_metrics(license_valid=lic.is_valid)
    return PlainTextResponse(body, media_type="text/plain; version=0.0.4")


@router.post("/auth/login", response_model=MeResponse, tags=["auth"])
async def auth_login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> MeResponse:
    settings = get_settings()
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("User-Agent")
    actor, raw_token, csrf_token = await auth_service.login(
        session,
        email=body.email,
        password=body.password,
        tenant_slug=body.tenant_slug,
        totp_code=body.totp_code,
        ip_address=client_ip,
        user_agent=user_agent,
        settings=settings,
    )
    await set_tenant_context(session, actor.tenant_id)
    permissions = await PolicyService.list_effective_permissions(session, actor)
    user_row = await session.get(User, actor.user_id)

    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    return MeResponse(
        tenant_id=actor.tenant_id,
        user_id=actor.user_id,
        email=actor.email,
        display_name=actor.display_name,
        permissions=permissions,
        csrf_token=csrf_token,
        totp_enabled=bool(user_row.totp_enabled) if user_row is not None else False,
    )


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
async def auth_logout(
    response: Response,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    settings = get_settings()
    await auth_service.logout(session, actor)
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/auth/me", response_model=MeResponse, tags=["auth"])
async def auth_me(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> MeResponse:
    await set_tenant_context(session, actor.tenant_id)
    permissions = await PolicyService.list_effective_permissions(session, actor)
    user_row = await session.get(User, actor.user_id)
    return MeResponse(
        tenant_id=actor.tenant_id,
        user_id=actor.user_id,
        email=actor.email,
        display_name=actor.display_name,
        permissions=permissions,
        csrf_token=actor.csrf_token,
        totp_enabled=bool(user_row.totp_enabled) if user_row is not None else False,
    )


@router.post("/auth/mfa/setup", response_model=MfaSetupOut, tags=["auth"])
async def auth_mfa_setup(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> MfaSetupOut:
    secret, uri = await auth_service.setup_mfa(session, actor)
    return MfaSetupOut(secret=secret, otpauth_uri=uri)


@router.post("/auth/mfa/enable", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
async def auth_mfa_enable(
    body: MfaCodeRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await auth_service.enable_mfa(session, actor, body.code)


@router.post("/auth/mfa/disable", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
async def auth_mfa_disable(
    body: MfaCodeRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await auth_service.disable_mfa(session, actor, body.code)


@router.get("/auth/sessions", response_model=list[SessionOut], tags=["auth"])
async def auth_sessions_list(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[SessionOut]:
    rows = await auth_service.list_active_sessions(session, actor)
    return [
        SessionOut(
            id=r.id,
            ip_address=r.ip_address,
            user_agent=r.user_agent,
            expires_at=r.expires_at,
            created_at=r.created_at,
            is_current=r.id == actor.session_id,
        )
        for r in rows
    ]


@router.delete("/auth/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
async def auth_sessions_revoke(
    session_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await auth_service.revoke_session(session, actor, session_id)


@router.post("/auth/logout-all", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
async def auth_logout_all(
    response: Response,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    settings = get_settings()
    await auth_service.logout_all(session, actor)
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/auth/password-reset/request", status_code=status.HTTP_202_ACCEPTED, tags=["auth"])
async def auth_password_reset_request(
    body: PasswordResetInitRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    await auth_service.request_password_reset(
        session, email=body.email, tenant_slug=body.tenant_slug
    )
    return {"status": "accepted"}


@router.post("/auth/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
async def auth_password_reset_confirm(
    body: PasswordResetConfirmRequest,
    session: AsyncSession = Depends(get_db),
) -> None:
    await auth_service.confirm_password_reset(
        session, token=body.token, new_password=body.new_password
    )


@router.get("/companies", response_model=PaginatedResponse[CompanyOut], tags=["companies"])
async def companies_list(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[CompanyOut]:
    rows, total = await org_service.list_companies(session, actor, limit=limit, offset=offset)
    return PaginatedResponse(
        items=[CompanyOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/companies",
    response_model=CompanyOut,
    status_code=status.HTTP_201_CREATED,
    tags=["companies"],
)
async def companies_create(
    body: CompanyCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CompanyOut:
    company = await org_service.create_company(session, actor, body)
    return CompanyOut.model_validate(company)


@router.patch("/companies/{company_id}", response_model=CompanyOut, tags=["companies"])
async def companies_update(
    company_id: UUID,
    body: CompanyUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CompanyOut:
    company = await org_service.update_company(session, actor, company_id, body)
    return CompanyOut.model_validate(company)


@router.get("/branches", response_model=PaginatedResponse[BranchOut], tags=["branches"])
async def branches_list(
    company_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[BranchOut]:
    rows, total = await org_service.list_branches(
        session, actor, company_id=company_id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[BranchOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/branches",
    response_model=BranchOut,
    status_code=status.HTTP_201_CREATED,
    tags=["branches"],
)
async def branches_create(
    body: BranchCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> BranchOut:
    branch = await org_service.create_branch(session, actor, body)
    return BranchOut.model_validate(branch)


@router.get("/parties", response_model=PaginatedResponse[PartyOut], tags=["parties"])
async def parties_list(
    search: str | None = Query(default=None, max_length=120),
    is_customer: bool | None = None,
    is_vendor: bool | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[PartyOut]:
    rows, total = await org_service.list_parties(
        session,
        actor,
        search=search,
        is_customer=is_customer,
        is_vendor=is_vendor,
        include_inactive=include_inactive,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[PartyOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/parties",
    response_model=PartyOut,
    status_code=status.HTTP_201_CREATED,
    tags=["parties"],
)
async def parties_create(
    body: PartyCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PartyOut:
    party = await org_service.create_party(session, actor, body)
    return PartyOut.model_validate(party)


@router.get("/parties/{party_id}", response_model=PartyOut, tags=["parties"])
async def parties_get(
    party_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PartyOut:
    party = await org_service.get_party(session, actor, party_id)
    return PartyOut.model_validate(party)


@router.patch("/parties/{party_id}", response_model=PartyOut, tags=["parties"])
async def parties_update(
    party_id: UUID,
    body: PartyUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PartyOut:
    party = await org_service.update_party(session, actor, party_id, body)
    return PartyOut.model_validate(party)
