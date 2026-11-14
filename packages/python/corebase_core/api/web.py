"""Minimal Phase 1 web shell (§30: login, authenticated navigation, user mgmt).

Deliberately server-rendered and small: it proves the platform's auth flow
and demonstrates UI visibility is NOT authorization — every fragment hides
actions the actor lacks permission for, while the backend re-authorizes
everything server-side (INV-15). No business modules, no ERP UX.

Login flows through the ONE authoritative authentication service (shared
with the API) — tenant-active and user-active enforcement, Argon2id, session
minting, and auditing cannot drift between the web and API surfaces.

Web transport security (H-02/H-03):
- every state-changing web form POST is cookie-authenticated and therefore
  requires a valid CSRF token (H-02). The token is cryptographically random,
  bound to the presented SESSION (server-side record — never client state),
  constant-time compared, delivered once per rendered form, never logged,
  and validated before ANY state change; missing/invalid/foreign-session
  tokens fail closed;
- GET routes remain strictly side-effect free: logout is POST-only (H-03) —
  a GET /logout can never revoke a session or alter state;
- the CSRF layer exists ONLY on the web surface: Bearer API clients are never
  burdened with browser-CSRF mechanics.
"""

import hashlib
import hmac
import secrets
from functools import partial
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError
from sqlalchemy import text

from ..audit import AuditService
from ..authentication import AuthenticationError, login_with_password
from ..db import is_unique_violation, tenant_session
from ..identity import hash_password
from ..policy import PolicyService
from ..settings import get_settings
from .language import LANGUAGE_COOKIE, browser_language, translate
from .routes.users import UserCreateRequest
from .security import SESSION_COOKIE, SecurityContext, get_policy, get_security_context

router = APIRouter(include_in_schema=False)

_templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))

#: Form field carrying the CSRF token.
CSRF_FORM_FIELD = "csrf_token"
CSRF_COOKIE = "corebase_csrf"


class LoginForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_slug: str
    email: str
    password: SecretStr


def _render(
    request: Request, template: str, *, status_code: int = 200, **kwargs: object
) -> HTMLResponse:
    language = browser_language(request)
    response = _templates.TemplateResponse(
        request,
        template,
        {**kwargs, "language": language, "t": partial(translate, language)},
        status_code=status_code,
    )
    if request.query_params.get("lang") in ("en", "az"):
        response.set_cookie(
            LANGUAGE_COOKIE,
            language,
            max_age=31536000,
            samesite="lax",
            secure=get_settings().env == "production",
        )
    csrf_token = kwargs.get("csrf_token")
    if isinstance(csrf_token, str):
        settings = get_settings()
        response.set_cookie(
            CSRF_COOKIE,
            csrf_token,
            httponly=True,
            samesite="strict",
            secure=settings.env == "production",
            path="/",
            max_age=settings.session_lifetime_minutes * 60,
        )
    return response


async def _issue_csrf_token(request: Request, ctx: SecurityContext) -> str:
    """Mint and store a per-session CSRF token (server-side, HTTP session).

    The token lives in the request-scoped cache keyed by the session id; the
    authoritative record is the ``sessions.csrf_token_hash`` column written
    lazily at first issue and committed with the request's own transaction.
    Binding to the SESSION (not a standalone cookie) makes the token useless
    on any other session (cross-session token = invalid) and rotates on
    re-login (a fresh session gets a fresh token).
    """
    stored = getattr(request.state, "csrf_token", None)
    if isinstance(stored, str) and stored:
        return stored
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        # Reuse only a token whose hash matches this server-side session.
        # Visiting another page must not invalidate an already-open form.
        candidate = request.cookies.get(CSRF_COOKIE, "")
        if candidate and len(candidate) <= 100:
            row = (
                await session.execute(
                    text("SELECT csrf_token_hash FROM sessions WHERE id = :sid"),
                    {"sid": str(ctx.session_id)},
                )
            ).first()
            digest = hashlib.sha256(candidate.encode()).hexdigest()
            if row and row[0] and hmac.compare_digest(digest, str(row[0])):
                request.state.csrf_token = candidate
                return candidate
        raw = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw.encode()).hexdigest()
        await session.execute(
            text("UPDATE sessions SET csrf_token_hash = :h WHERE id = :sid"),
            {"h": token_hash, "sid": str(ctx.session_id)},
        )
    request.state.csrf_token = raw
    return raw


async def _validate_csrf(request: Request, ctx: SecurityContext, form_token: str | None) -> None:
    """Fail closed unless the form token matches THIS session's CSRF record.

    Constant-time comparison of SHA-256 digests (the stored value is a hash;
    the presented token is hashed the same way before comparison, so raw
    tokens never need to be stored or logged). Any mismatch — missing,
    malformed, stale, or issued for a DIFFERENT session — rejects the request
    with 403 before any state change is attempted.
    """
    if not form_token:
        raise HTTPException(status_code=403, detail="Missing CSRF token")
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = (
            await session.execute(
                text("SELECT csrf_token_hash FROM sessions WHERE id = :sid"),
                {"sid": str(ctx.session_id)},
            )
        ).first()
    stored_hash = str(row[0]) if row and row[0] else ""
    if not stored_hash:
        # No token ever issued for this session — the form could not have
        # come from a server-rendered page of this session.
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
    presented_hash = hashlib.sha256(form_token.encode()).hexdigest()
    if not hmac.compare_digest(presented_hash, stored_hash):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")


async def _guarded_form(request: Request, ctx: SecurityContext) -> dict[str, str]:
    """Parse a state-changing form POST after CSRF validation (H-02).

    Returns the form fields. Raises 403 when the CSRF token is missing or
    does not match the presented session's server-side record.
    """
    form = await request.form()
    token = form.get(CSRF_FORM_FIELD)
    await _validate_csrf(request, ctx, str(token) if token else None)
    return {str(k): str(v) for k, v in form.multi_items() if k != CSRF_FORM_FIELD}


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    return _render(request, "login.html", error=None)


@router.post("/login", response_model=None)
async def login_submit(request: Request) -> HTMLResponse | RedirectResponse:
    form = await request.form()
    tenant_slug = str(form.get("tenant_slug", "")).strip()
    email = str(form.get("email", "")).strip()
    password = str(form.get("password", ""))

    # Input bounds matching LoginRequest (FINDING-05) to prevent Argon2 DoS.
    # Uniform failure returns _render_login_error to prevent user enumeration.
    if len(tenant_slug) > 100 or len(email) > 320 or len(password) > 200:
        return _render_login_error(request)

    settings = get_settings()
    try:
        result = await login_with_password(
            settings, tenant_slug=tenant_slug, email=email, password=password
        )
    except AuthenticationError:
        # Uniform failure — identical to the API surface (no state leakage).
        return _render_login_error(request)

    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=result.raw_token,
        httponly=True,
        samesite="lax",
        secure=settings.env == "production",
        path="/",
        max_age=settings.session_lifetime_minutes * 60,
    )
    return response


def _render_login_error(request: Request) -> HTMLResponse:
    return _render(request, "login.html", status_code=401, error="Invalid credentials.")


@router.post("/logout", status_code=303)
async def logout(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    request: Request,
) -> RedirectResponse:
    """Revoke the PRESENTED session and clear the web cookie (POST-only, H-03).

    Logout is a state-changing, cookie-authenticated act: it requires the
    CSRF token of the session being revoked (H-02). Under the V-02 credential
    contract the presented credentials must already agree on ONE live session,
    so logout revokes exactly that session — never a sibling credential.
    GET /logout does not exist: a logout can never be triggered by link
    prefetching, image tags, or any side-effect-free request method.
    """
    await _validate_csrf_from_form(request, ctx)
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
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(key=SESSION_COOKIE, path="/")
    response.delete_cookie(key=CSRF_COOKIE, path="/")
    return response


async def _validate_csrf_from_form(request: Request, ctx: SecurityContext) -> None:
    """CSRF validation for the logout form (same rules as _guarded_form)."""
    form = await request.form()
    token = form.get(CSRF_FORM_FIELD)
    await _validate_csrf(request, ctx, str(token) if token else None)


@router.get("/", response_class=HTMLResponse)
async def shell(
    request: Request,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> HTMLResponse:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        user_row = (
            await session.execute(
                text("SELECT display_name FROM users WHERE id = :uid"),
                {"uid": str(ctx.user_id)},
            )
        ).first()
    assert user_row is not None  # live session implies a live user row
    # Navigation visibility derives from PolicyService — UI visibility is NOT
    # authorization; every backend route re-authorizes (INV-15).
    can_users = policy.check("corebase.users.read").allowed
    can_modules = policy.check("corebase.modules.read").allowed
    can_approvals = policy.check("corebase.approvals.read").allowed
    can_audit = policy.check("corebase.audit.read").allowed
    csrf_token = await _issue_csrf_token(request, ctx)
    return _render(
        request,
        "shell.html",
        display_name=str(user_row[0]),
        can_users=can_users,
        can_modules=can_modules,
        can_approvals=can_approvals,
        can_audit=can_audit,
        csrf_token=csrf_token,
    )


@router.get("/modules-ui", response_class=HTMLResponse)
async def modules_page(
    request: Request,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> HTMLResponse:
    """A plain-language view of the tenant's modules; role checks stay server-side."""
    policy.require("corebase.modules.read")
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        records = (
            await session.execute(
                text(
                    "SELECT name, manifest->>'display_name', state FROM modules"
                    " ORDER BY name LIMIT 200"
                )
            )
        ).all()
    available = getattr(request.app.state, "module_names", None)
    modules = [r for r in records if available is None or r[0] in available]
    return _render(
        request,
        "modules.html",
        modules=modules,
        csrf_token=await _issue_csrf_token(request, ctx),
    )


@router.post("/users-ui/create")
async def users_page_create(
    request: Request,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> RedirectResponse:
    try:
        policy.require("corebase.users.manage")
    except PermissionError as exc:
        raise HTTPException(403, "Forbidden") from exc
    fields = await _guarded_form(request, ctx)
    email = fields.get("email", "")
    display_name = fields.get("display_name", "")
    password = fields.get("password", "")
    try:
        body = UserCreateRequest(email=email, display_name=display_name, password=password)
    except ValidationError:
        return RedirectResponse("/users-ui", status_code=303)
    email, display_name = body.email, body.display_name
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        exists = (
            await session.execute(
                text("SELECT 1 FROM users WHERE email = :email"), {"email": email}
            )
        ).first()
        if exists:
            return RedirectResponse("/users-ui", status_code=303)
        user_id = uuid4()
        try:
            await session.execute(
                text(
                    "INSERT INTO users (id, tenant_id, email, display_name, password_hash)"
                    " VALUES (:id, :tid, :email, :name, :hash)"
                ),
                {
                    "id": str(user_id),
                    "tid": str(ctx.tenant_id),
                    "email": email,
                    "name": display_name,
                    "hash": hash_password(password),
                },
            )
        except Exception as exc:
            if is_unique_violation(exc):
                # Duplicate-submission race lost the uq_users_tenant_email
                # insert (H-06): a conflict, not a server error.
                return RedirectResponse("/users-ui", status_code=303)
            raise
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.users.created",
            resource_type="user",
            resource_id=str(user_id),
            context={"email": email},
        )
    return RedirectResponse("/users-ui", status_code=303)


@router.post("/users-ui/{user_id}/disable")
async def users_page_disable(
    user_id: UUID,
    request: Request,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> RedirectResponse:
    try:
        policy.require("corebase.users.manage")
    except PermissionError as exc:
        raise HTTPException(403, "Forbidden") from exc
    await _guarded_form(request, ctx)
    if user_id == ctx.user_id:
        raise HTTPException(409, "You cannot disable your own account")
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        result = await session.execute(
            text("UPDATE users SET disabled_at = NOW() WHERE id = :uid AND disabled_at IS NULL"),
            {"uid": str(user_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            return RedirectResponse("/users-ui", status_code=303)
        await session.execute(
            text(
                "UPDATE sessions SET revoked_at = NOW() WHERE user_id = :uid AND revoked_at IS NULL"
            ),
            {"uid": str(user_id)},
        )
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.users.disabled",
            resource_type="user",
            resource_id=str(user_id),
        )
    return RedirectResponse("/users-ui", status_code=303)


@router.post("/users-ui/{user_id}/assign-role")
async def users_page_assign_role(
    user_id: UUID,
    request: Request,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> RedirectResponse:
    try:
        policy.require("corebase.roles.manage")
    except PermissionError as exc:
        raise HTTPException(403, "Forbidden") from exc
    fields = await _guarded_form(request, ctx)
    role_id = fields.get("role_id", "")
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        dup = (
            await session.execute(
                text("SELECT 1 FROM user_roles WHERE user_id = :uid AND role_id = :rid"),
                {"uid": str(user_id), "rid": role_id},
            )
        ).first()
        if dup is None:
            try:
                await session.execute(
                    text(
                        "INSERT INTO user_roles (id, tenant_id, user_id, role_id)"
                        " VALUES (gen_random_uuid(), :tid, :uid, :rid)"
                    ),
                    {"tid": str(ctx.tenant_id), "uid": str(user_id), "rid": role_id},
                )
            except Exception as exc:
                if is_unique_violation(exc):
                    # Duplicate assignment race lost uq_user_roles (H-06):
                    # idempotent outcome — the role IS assigned once.
                    return RedirectResponse("/users-ui", status_code=303)
                raise
            await AuditService(session).record(
                tenant_id=ctx.tenant_id,
                actor_type="user",
                actor_id=str(ctx.user_id),
                action="corebase.audit.permission_granted",
                resource_type="user_role",
                resource_id=str(user_id),
                context={"role_id": role_id},
            )
    return RedirectResponse("/users-ui", status_code=303)


@router.get("/users-ui", response_class=HTMLResponse, response_model=None)
async def users_page(
    request: Request,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
    limit: int = 50,
    offset: int = 0,
) -> HTMLResponse:
    if not policy.check("corebase.users.read").allowed:
        raise HTTPException(403, "Forbidden")
    if limit < 1 or limit > 200 or offset < 0:
        raise HTTPException(422, "Invalid page")
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, email, display_name, disabled_at FROM users"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": limit + 1, "offset": offset},
            )
        ).all()
        roles = (
            await session.execute(text("SELECT id, name FROM roles ORDER BY name LIMIT 200"))
        ).all()
    can_manage = policy.check("corebase.users.manage").allowed
    can_assign = policy.check("corebase.roles.manage").allowed
    csrf_token = await _issue_csrf_token(request, ctx)
    return _render(
        request,
        "users.html",
        users=rows[:limit],
        roles=roles,
        can_manage=can_manage,
        can_assign=can_assign,
        csrf_token=csrf_token,
        previous_offset=max(0, offset - limit) if offset else None,
        next_offset=offset + limit if len(rows) > limit else None,
        limit=limit,
    )


__all__ = ["CSRF_FORM_FIELD", "router"]
