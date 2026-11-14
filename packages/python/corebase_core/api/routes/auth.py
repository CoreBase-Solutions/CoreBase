"""Authentication routes — login, logout, current principal (§12, §13).

Login trust flow: ALL security decisions live in the ONE authoritative
authentication service (``corebase_core.authentication``) shared by the API
route, the web shell, and service helpers — active tenant + active user +
Argon2id + session minting + audit, uniformly. This layer only handles
transport: cookie setting, response shapes, and the uniform 401 problem.

Uniform failures: unknown tenant / disabled tenant / unknown email / bad
password / disabled user are externally indistinguishable (generic 401).
Authenticated request resolution (token → session) goes through
``corebase_resolve_session`` (migration 0002, resolver refreshed by 0004),
the single deliberate privileged read.
"""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text

from ...account_recovery import (
    change_password,
    request_recovery,
    reset_password,
)
from ...audit import AuditService
from ...authentication import AuthenticationError, login_with_password
from ...db import tenant_session
from ...settings import get_settings
from ..language import recovery_delivery
from ..security import SESSION_COOKIE, SecurityContext, get_security_context

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    """Login body. The tenant is chosen by slug; never by client-supplied id."""

    model_config = ConfigDict(extra="forbid")

    tenant_slug: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=200)


class LoginResponse(BaseModel):
    """The raw session token is returned exactly once (Bearer usage)."""

    model_config = ConfigDict(extra="forbid")

    token: str
    token_type: str = "bearer"
    user_id: str
    tenant_id: str
    display_name: str


class MeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    tenant_id: str
    display_name: str
    email: str


class RecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_slug: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=320)


class ResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_slug: str = Field(min_length=1, max_length=100)
    token: SecretStr = Field(min_length=32, max_length=200)
    new_password: SecretStr = Field(min_length=8, max_length=200)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr = Field(min_length=1, max_length=200)
    new_password: SecretStr = Field(min_length=8, max_length=200)


@router.post("/recover", status_code=status.HTTP_202_ACCEPTED)
async def recover(
    body: RecoveryRequest, background: BackgroundTasks, request: Request
) -> dict[str, str]:
    settings = get_settings()
    delivery = recovery_delivery(request)
    if delivery is None:
        raise HTTPException(
            503, "Email recovery is not configured. Contact your workspace administrator."
        )
    background.add_task(request_recovery, settings, body.tenant_slug, body.email, delivery)
    return {"message": "If an active account matches, a reset link will be emailed to it."}


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset(body: ResetRequest, response: Response) -> None:
    if not await reset_password(
        get_settings(),
        body.tenant_slug,
        body.token.get_secret_value(),
        body.new_password.get_secret_value(),
    ):
        raise HTTPException(400, "This reset link is invalid or expired. Request a new link.")
    response.delete_cookie(key=SESSION_COOKIE, path="/")


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change(
    body: ChangePasswordRequest,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> None:
    if body.current_password.get_secret_value() == body.new_password.get_secret_value():
        raise HTTPException(400, "Choose a different password")
    if not await change_password(
        get_settings(),
        ctx.tenant_id,
        ctx.user_id,
        body.current_password.get_secret_value(),
        body.new_password.get_secret_value(),
    ):
        raise HTTPException(400, "Current password is incorrect")
    response.delete_cookie(key=SESSION_COOKIE, path="/")


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, response: Response) -> LoginResponse:
    settings = get_settings()
    try:
        result = await login_with_password(
            settings,
            tenant_slug=body.tenant_slug,
            email=body.email,
            password=body.password.get_secret_value(),
        )
    except AuthenticationError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials") from exc

    response.set_cookie(
        key=SESSION_COOKIE,
        value=result.raw_token,
        httponly=True,
        samesite="lax",
        secure=settings.env == "production",
        path="/",
        max_age=settings.session_lifetime_minutes * 60,
    )
    return LoginResponse(
        token=result.raw_token,
        user_id=str(result.user_id),
        tenant_id=str(result.tenant_id),
        display_name=result.display_name,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    response: Response,
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        await session.execute(
            text("UPDATE sessions SET revoked_at = NOW() WHERE id = :sid"),
            {"sid": str(ctx.session_id)},
        )
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.audit.session_revoked",
            resource_type="session",
            resource_id=str(ctx.session_id),
        )
    response.delete_cookie(key=SESSION_COOKIE, path="/")


@router.get("/me", response_model=MeResponse)
async def me(ctx: Annotated[SecurityContext, Depends(get_security_context)]) -> MeResponse:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = (
            await session.execute(
                text("SELECT display_name, email FROM users WHERE id = :uid"),
                {"uid": str(ctx.user_id)},
            )
        ).first()
    if row is None:  # session valid but user vanished — fail safely
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session")
    return MeResponse(
        user_id=str(ctx.user_id),
        tenant_id=str(ctx.tenant_id),
        display_name=str(row[0]),
        email=str(row[1]),
    )


__all__ = ["router"]
