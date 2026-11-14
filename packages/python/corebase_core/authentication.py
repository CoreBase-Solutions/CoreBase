"""THE single authoritative password-authentication path (§12, §13).

Every login — API route, web shell, service/bootstrap helper — flows through
this module. Duplicated authentication logic is a security hazard (rule drift
between implementations); here the shared decisions live in exactly one place:

- the tenant must exist AND be active (``tenants.disabled_at IS NULL``) —
  a disabled tenant can never establish a new authenticated session;
- the user must exist AND be active (``users.disabled_at IS NULL``);
- passwords verify through Argon2id only;
- unknown principals consume an equivalent verification workload (dummy
  Argon2 verify) to blunt timing probes;
- failures are UNIFORM and carry no diagnostic payload (no account/tenant
  state disclosure);
- session minting: 256-bit random token, only its SHA-256 hash persisted;
- login outcomes are audited (security-sensitive, hash-chained) whenever the
  tenant scope is known.

Transport concerns (cookies, redirects, Bearer headers, response shapes)
stay in the API/web layers — this module is the domain choke point only.
Login rate limiting remains a deliberate future extension: it belongs at this
seam (per-tenant + per-principal counters around :func:`login_with_password`),
not in each transport.
"""

import hashlib
from dataclasses import dataclass
from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditService
from .db import get_session_factory, tenant_session
from .identity import hash_password, new_session_token, session_expiry, verify_password
from .settings import Settings, get_settings

#: Pre-computed Argon2id hash of a throwaway value — equalizes verification
#: work when the principal does not exist (timing hygiene).
_DUMMY_HASH = hash_password(hashlib.sha256(b"corebase-timing-equalizer").hexdigest())

#: The ONE credential lookup: active tenant JOIN active user. A disabled
#: tenant makes every principal row invisible — the same uniform failure as
#: an unknown email (fail closed, no tenant-state disclosure).
_USER_LOOKUP = (
    "SELECT u.id, u.password_hash, u.display_name, u.disabled_at"
    " FROM users u"
    " JOIN tenants t ON t.id = u.tenant_id AND t.disabled_at IS NULL"
    " WHERE u.tenant_id = :tid AND u.email = :email"
)


class AuthenticationError(Exception):
    """Uniform authentication failure — deliberately carries NO detail."""


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    """The verified principal (active tenant + active user)."""

    tenant_id: UUID
    user_id: UUID
    display_name: str


@dataclass(frozen=True, slots=True)
class AuthResult:
    """A completed password login (new server-side session minted)."""

    tenant_id: UUID
    user_id: UUID
    session_id: UUID
    display_name: str
    raw_token: str


@dataclass(frozen=True, slots=True)
class _Verification:
    """Internal outcome of credential verification (audit-annotated)."""

    user: AuthenticatedUser | None
    #: Set when a principal row existed (known user failed for some reason) —
    #: lets callers attribute the audit event to the account, never to the
    #: submitted email of an UNKNOWN principal.
    seen_user_id: UUID | None


async def _verify_credentials(
    session: AsyncSession, *, tenant_id: UUID, email: str, password: str
) -> _Verification:
    """Verify credentials inside the tenant's runtime context (fail closed)."""
    row = (
        await session.execute(
            text(_USER_LOOKUP),
            {"tid": str(tenant_id), "email": email},
        )
    ).first()
    if row is None:
        # Unknown email OR disabled tenant: identical uniform failure with
        # equivalent Argon2 workload (timing hygiene).
        verify_password(_DUMMY_HASH, password)
        return _Verification(user=None, seen_user_id=None)
    user_id, password_hash, display_name, user_disabled_at = row
    if user_disabled_at is not None or not verify_password(password_hash, password):
        return _Verification(user=None, seen_user_id=UUID(str(user_id)))
    return _Verification(
        user=AuthenticatedUser(
            tenant_id=tenant_id,
            user_id=UUID(str(user_id)),
            display_name=str(display_name),
        ),
        seen_user_id=UUID(str(user_id)),
    )


async def mint_session(
    session: AsyncSession, *, tenant_id: UUID, user_id: UUID
) -> tuple[UUID, str]:
    """Issue one server-side session; return ``(session_id, raw_token)``.

    The raw token exists only here — returned once to the transport layer;
    only its SHA-256 hash is persisted. Fresh token on every login (no token
    reuse → no fixation carry-over).
    """
    raw_token, token_hash = new_session_token()
    settings = get_settings()
    session_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO sessions (id, tenant_id, user_id, token_hash, expires_at, method)"
            " VALUES (:id, :tid, :uid, :thash, :exp, 'password')"
        ),
        {
            "id": str(session_id),
            "tid": str(tenant_id),
            "uid": str(user_id),
            "thash": token_hash,
            "exp": session_expiry(settings.session_lifetime_minutes),
        },
    )
    return session_id, raw_token


async def authenticate_user_in_tenant(
    session: AsyncSession, *, tenant_id: UUID, email: str, password: str
) -> AuthenticatedUser | None:
    """Service-level credential verification for a caller-managed session.

    Enforces the SAME rules as the interactive login path (active tenant +
    active user + Argon2id) without auditing or session minting. Used by
    ``bootstrap.authenticate`` so service paths cannot drift from the API.
    """
    verification = await _verify_credentials(
        session, tenant_id=tenant_id, email=email, password=password
    )
    return verification.user


async def login_with_password(
    settings: Settings,
    *,
    tenant_slug: str,
    email: str,
    password: str,
    audit: bool = True,
) -> AuthResult:
    """The ONE interactive password login (tenant → user → session → audit).

    Raises :class:`AuthenticationError` on ANY failure — unknown tenant,
    disabled tenant, unknown email, disabled user, bad password. Externally
    uniform; internally audited whenever the tenant scope exists.

    This is the designated seam for future rate limiting (per-tenant and
    per-principal counters wrap exactly this function).
    """
    factory = get_session_factory(settings)
    async with factory() as probe:
        tenant_row = (
            await probe.execute(
                text("SELECT id, disabled_at FROM tenants WHERE slug = :slug"),
                {"slug": tenant_slug},
            )
        ).first()
    if tenant_row is None:
        verify_password(_DUMMY_HASH, password)
        raise AuthenticationError("invalid credentials")
    tenant_id = UUID(str(tenant_row[0]))
    tenant_disabled = tenant_row[1] is not None

    async with tenant_session(settings, tenant_id) as session:
        audit_service = AuditService(session)

        if tenant_disabled:
            # Fail closed. The attempt is audited (with only the submitted
            # email — the tenant is real, so tenant-scoped audit works), and
            # verification workload is equalized before the uniform error.
            verify_password(_DUMMY_HASH, password)
            if audit:
                await audit_service.record(
                    tenant_id=tenant_id,
                    actor_type="user",
                    actor_id=email,
                    action="corebase.audit.login_failed",
                    resource_type="session",
                    context={"reason": "tenant_disabled"},
                )
            raise AuthenticationError("invalid credentials")

        verification = await _verify_credentials(
            session, tenant_id=tenant_id, email=email, password=password
        )
        if verification.user is None:
            if audit:
                await audit_service.record(
                    tenant_id=tenant_id,
                    actor_type="user",
                    actor_id=(
                        str(verification.seen_user_id) if verification.seen_user_id else email
                    ),
                    action="corebase.audit.login_failed",
                    resource_type="session",
                )
            raise AuthenticationError("invalid credentials")

        session_id, raw_token = await mint_session(
            session, tenant_id=tenant_id, user_id=verification.user.user_id
        )
        if audit:
            await audit_service.record(
                tenant_id=tenant_id,
                actor_type="user",
                actor_id=str(verification.user.user_id),
                action="corebase.audit.login_succeeded",
                resource_type="session",
                resource_id=str(session_id),
            )
        return AuthResult(
            tenant_id=tenant_id,
            user_id=verification.user.user_id,
            session_id=session_id,
            display_name=verification.user.display_name,
            raw_token=raw_token,
        )


def password_argument(password: str | SecretStr) -> str:
    """Normalize a password that may arrive as ``SecretStr`` or ``str``."""
    return password.get_secret_value() if isinstance(password, SecretStr) else password


__all__ = [
    "AuthResult",
    "AuthenticatedUser",
    "AuthenticationError",
    "authenticate_user_in_tenant",
    "login_with_password",
    "mint_session",
    "password_argument",
]
