"""API security layer — the trusted server-side context (§50, §53).

- Session resolution uses ``corebase_resolve_session`` (SECURITY DEFINER,
  migration 0002) — the single deliberate privileged path, keyed by the
  SHA-256 of the presented token. A wrong token yields zero rows → 401.
- The tenant/actor context is derived ONLY from the session row. Client
  headers can NEVER influence tenancy (a forged ``X-Tenant-Id`` is ignored).
- PolicyService is constructed per-request from the actor's explicit role
  assignments, resolved inside the actor's own tenant context (RLS-scoped).
- ``require_permission`` is the single authorization dependency: every
  protected route declares its permission; denial raises HTTP 403.

Credential contract (V-02, authoritative):
    A request presenting MULTIPLE credentials (Bearer + session cookie) is
    accepted only when every presented credential resolves to the SAME valid
    live session; otherwise the request fails closed with 401. Rationale:

    - login issues ONE session per call but the transport layer may deliver
      its token as a Bearer header (API clients), an httpOnly cookie (web
      shell), or both — so Bearer and Cookie normally denote the SAME
      session for the same principal;
    - when they denote DIFFERENT sessions, fixed priority (e.g. Bearer
      first) lets one credential survive the other's logout: the reviewed
      attack revoked the cookie session while the ignored Bearer retained
      full authority on state-changing routes;
    - any disagreement (different sessions, different users/tenants, one
      credential invalid/revoked/expired while the other is valid) is
      ambiguous authority and MUST be rejected, never resolved by priority.

    Single-credential requests behave exactly as before (one credential, one
    session — nothing to disagree with). Session revocation therefore always
    terminates the authority of the session that was revoked.
"""

import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy import text

from corebase_contracts import Actor

from ..db import tenant_session
from ..policy import PolicyService
from ..settings import get_settings

#: httpOnly cookie name for the web shell; Bearer tokens are honored too.
SESSION_COOKIE = "corebase_session"


@dataclass(frozen=True, slots=True)
class SecurityContext:
    """The trusted per-request context (server-derived, immutable)."""

    session_id: UUID
    tenant_id: UUID
    user_id: UUID
    actor: Actor


def _bearer_token(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value:
        return None
    return value


async def _resolve_session(raw_token: str) -> tuple[UUID, UUID, UUID] | None:
    """Resolve ONE presented credential to ``(session_id, tenant_id, user_id)``.

    Returns ``None`` when the credential does not resolve to a valid live
    session (unknown, revoked, expired, or disabled-tenant session).
    The credential is opaque; only its hash is queried.
    """
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    settings = get_settings()
    # The resolver runs OUTSIDE tenant context by design (it discovers the
    # tenant). It reads only the one live session matching the hash.
    from ..db import get_session_factory

    factory = get_session_factory(settings)
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT * FROM corebase_resolve_session(:th)"),
                {"th": token_hash},
            )
        ).first()
    if row is None:
        return None
    return UUID(str(row[0])), UUID(str(row[1])), UUID(str(row[2]))


_NOT_AUTHENTICATED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)
_INVALID_SESSION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired session",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_security_context(
    corebase_session: Annotated[str | None, Cookie()] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> SecurityContext:
    """Resolve the request's security context from its session credential(s).

    V-02 contract: with exactly one credential, that credential must resolve
    to a valid live session. With BOTH a Bearer token and a session cookie,
    both MUST resolve to the SAME valid live session — any disagreement
    (different session, different user/tenant, one invalid/revoked/expired)
    fails closed with 401. Ambiguous authority is never resolved by fixed
    priority, so revoking one transport always terminates its authority.
    """
    bearer = _bearer_token(authorization)
    cookie = corebase_session

    if not bearer and not cookie:
        raise _NOT_AUTHENTICATED

    if bearer and cookie:
        # Both presented: they must agree on ONE valid live session.
        if bearer == cookie:
            same_token: str = bearer
            resolved = await _resolve_session(same_token)
            if resolved is None:
                raise _INVALID_SESSION
        else:
            bearer_resolved = await _resolve_session(bearer)
            cookie_resolved = await _resolve_session(cookie)
            if (
                bearer_resolved is None
                or cookie_resolved is None
                or bearer_resolved != cookie_resolved
            ):
                # Different sessions, different principals, or one credential
                # invalid/revoked/expired while the other is valid — fail
                # closed; neither credential may win by priority.
                raise _INVALID_SESSION
            resolved = bearer_resolved
        session_id, tenant_id, user_id = resolved
    else:
        raw_token = bearer or cookie
        assert raw_token is not None  # narrowed above
        resolved_single = await _resolve_session(raw_token)
        if resolved_single is None:
            raise _INVALID_SESSION
        session_id, tenant_id, user_id = resolved_single

    return SecurityContext(
        session_id=session_id,
        tenant_id=tenant_id,
        user_id=user_id,
        actor=Actor(type="user", id=str(user_id)),
    )


async def get_policy(
    request: Request,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> PolicyService:
    """Build the request's PolicyService from explicit role assignments.

    Permission resolution runs inside the actor's own tenant context; the
    resulting permission set is exactly what RLS allowed the actor to see.
    """
    settings = get_settings()
    module_names = getattr(request.app.state, "module_names", ())
    module_permissions: dict[str, frozenset[str]] = {name: frozenset() for name in module_names}
    active_modules: set[str] = set()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT rp.permission, ur.role_id FROM user_roles ur"
                    " JOIN role_permissions rp ON rp.role_id = ur.role_id"
                    " WHERE ur.user_id = :uid"
                ),
                {"uid": str(ctx.user_id)},
            )
        ).all()

        if module_names:
            module_rows = (
                await session.execute(
                    text("SELECT name, consented_permissions FROM modules WHERE state = 'enabled'")
                )
            ).all()
            for name, consented in module_rows:
                if name in module_permissions:
                    active_modules.add(name)
                    module_permissions[name] = frozenset(consented or [])

    permissions: set[str] = set()
    role_map: dict[str, set[UUID]] = {}
    for permission, role_id in rows:
        permissions.add(str(permission))
        role_map.setdefault(str(permission), set()).add(UUID(str(role_id)))
    return PolicyService(
        actor=ctx.actor,
        tenant_id=ctx.tenant_id,
        permissions=frozenset(permissions),
        role_map={p: frozenset(r) for p, r in role_map.items()},
        module_permissions=module_permissions,
        active_modules=frozenset(active_modules),
    )


def require_permission(permission: str) -> Callable[[PolicyService], Awaitable[PolicyService]]:
    """Authorization dependency factory — the single authorization choke point.

    Usage: ``deps=[Depends(require_permission("corebase.users.read"))]``.
    """

    async def _checker(
        policy: Annotated[PolicyService, Depends(get_policy)],
    ) -> PolicyService:
        try:
            policy.require(permission)
        except PermissionError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden",
            ) from exc
        return policy

    return _checker


__all__ = [
    "SESSION_COOKIE",
    "SecurityContext",
    "get_policy",
    "get_security_context",
    "require_permission",
]
