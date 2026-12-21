"""Authentication service: Argon2id login, TOTP MFA, sessions, CSRF, and password reset."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService, OutboxService
from corebase.core.config import Settings, get_settings
from corebase.core.db import set_tenant_context
from corebase.core.errors import ConflictError, NotFoundError, UnauthorizedError, ValidationError
from corebase.core.models import PasswordResetToken, Session, Tenant, User
from corebase.core.policy import Actor
from corebase.core.security import (
    generate_opaque_token,
    hash_password_async,
    hash_token,
    password_needs_rehash,
    verify_dummy_password_async,
    verify_password_async,
)
from corebase.core.totp import build_otpauth_uri, generate_totp_secret, verify_totp

PASSWORD_RESET_TTL_MINUTES = 30


async def _resolve_login_tenant_id(
    session: AsyncSession,
    *,
    email: str,
    tenant_slug: str | None,
) -> UUID | None:
    if tenant_slug:
        return await session.scalar(
            select(Tenant.id).where(
                Tenant.slug == tenant_slug.strip().lower(),
                Tenant.is_active.is_(True),
            )
        )

    rows = (
        await session.execute(
            text("SELECT tenant_id, tenant_slug FROM core_resolve_login_tenants(:email)"),
            {"email": email},
        )
    ).all()
    if len(rows) != 1:
        # Never reveal whether 0 or >1 tenants match this email without tenant_slug.
        return None
    return UUID(str(rows[0][0]))


async def login(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    tenant_slug: str | None = None,
    totp_code: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    settings: Settings | None = None,
) -> tuple[Actor, str, str]:
    """Authenticate a user (with optional TOTP MFA), create opaque session, and audit."""
    cfg = settings or get_settings()
    normalized_email = email.strip().lower()
    tenant_id = await _resolve_login_tenant_id(
        session, email=normalized_email, tenant_slug=tenant_slug
    )
    if tenant_id is None:
        await verify_dummy_password_async(password)
        raise UnauthorizedError("Invalid credentials.")

    await set_tenant_context(session, tenant_id)

    user = await session.scalar(
        select(User).where(
            func.lower(User.email) == normalized_email,
            User.is_active.is_(True),
        )
    )
    if user is None:
        await verify_dummy_password_async(password)
        raise UnauthorizedError("Invalid credentials.")

    if not await verify_password_async(password, user.password_hash):
        raise UnauthorizedError("Invalid credentials.")

    if user.totp_enabled:
        if not totp_code:
            raise UnauthorizedError("MFA verification code required.")
        if not user.totp_secret or not verify_totp(user.totp_secret, totp_code):
            raise UnauthorizedError("Invalid MFA verification code.")

    if password_needs_rehash(user.password_hash):
        user.password_hash = await hash_password_async(password)

    raw_token = generate_opaque_token()
    csrf_token = generate_opaque_token()
    now = datetime.now(UTC)

    db_session = Session(
        tenant_id=tenant_id,
        user_id=user.id,
        token_hash=hash_token(raw_token),
        csrf_token=csrf_token,
        ip_address=ip_address[:64] if ip_address else None,
        user_agent=user_agent[:255] if user_agent else None,
        expires_at=now + timedelta(hours=cfg.session_ttl_hours),
    )
    session.add(db_session)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=tenant_id,
        actor_id=user.id,
        action="core.auth.login",
        resource_type="session",
        resource_id=db_session.id,
        payload={"mfa": user.totp_enabled},
    )
    await session.commit()

    actor = Actor(
        tenant_id=tenant_id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        session_id=db_session.id,
        csrf_token=csrf_token,
    )
    return actor, raw_token, csrf_token


async def resolve_session(session: AsyncSession, raw_token: str) -> Actor:
    """Resolve an opaque session cookie and bind PostgreSQL RLS to its tenant."""
    if not raw_token:
        raise UnauthorizedError("Authentication required.")

    token_hash = hash_token(raw_token)
    tenant_id_raw = await session.scalar(
        text("SELECT core_lookup_session_tenant(:token_hash)"),
        {"token_hash": token_hash},
    )
    if tenant_id_raw is None:
        raise UnauthorizedError("Invalid or expired session.")

    tenant_id = tenant_id_raw if isinstance(tenant_id_raw, UUID) else UUID(str(tenant_id_raw))
    await set_tenant_context(session, tenant_id)

    now = datetime.now(UTC)
    row = (
        await session.execute(
            select(Session, User)
            .join(User, (User.tenant_id == Session.tenant_id) & (User.id == Session.user_id))
            .where(
                Session.token_hash == token_hash,
                Session.revoked_at.is_(None),
                Session.expires_at > now,
                User.is_active.is_(True),
            )
        )
    ).first()
    if row is None:
        raise UnauthorizedError("Invalid or expired session.")

    db_session, user = row
    return Actor(
        tenant_id=tenant_id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        session_id=db_session.id,
        csrf_token=db_session.csrf_token,
    )


async def logout(session: AsyncSession, actor: Actor) -> None:
    """Revoke the actor's active session and audit the logout."""
    if actor.session_id is None:
        return
    db_session = await session.get(Session, actor.session_id)
    if db_session is not None and db_session.revoked_at is None:
        db_session.revoked_at = datetime.now(UTC)
        AuditService.record(
            session,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="core.auth.logout",
            resource_type="session",
            resource_id=db_session.id,
        )
        await session.commit()


async def list_active_sessions(session: AsyncSession, actor: Actor) -> list[Session]:
    """Return all currently active (non-revoked, unexpired) sessions for the actor."""
    now = datetime.now(UTC)
    return list(
        (
            await session.scalars(
                select(Session)
                .where(
                    Session.user_id == actor.user_id,
                    Session.revoked_at.is_(None),
                    Session.expires_at > now,
                )
                .order_by(Session.created_at.desc())
            )
        ).all()
    )


async def revoke_session(session: AsyncSession, actor: Actor, session_id: UUID) -> None:
    """Revoke a specific session owned by the actor."""
    db_sess = await session.scalar(
        select(Session)
        .where(Session.id == session_id, Session.user_id == actor.user_id)
        .with_for_update()
    )
    if db_sess is None:
        raise NotFoundError("Session not found.")
    if db_sess.revoked_at is None:
        db_sess.revoked_at = datetime.now(UTC)
        AuditService.record(
            session,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="core.auth.session_revoked",
            resource_type="session",
            resource_id=db_sess.id,
        )
        await session.commit()


async def logout_all(session: AsyncSession, actor: Actor) -> int:
    """Revoke ALL active sessions for the actor across all devices."""
    now = datetime.now(UTC)
    active = list(
        (
            await session.scalars(
                select(Session)
                .where(
                    Session.user_id == actor.user_id,
                    Session.revoked_at.is_(None),
                    Session.expires_at > now,
                )
                .with_for_update()
            )
        ).all()
    )
    for sess in active:
        sess.revoked_at = now
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.auth.logout_all",
        resource_type="user",
        resource_id=actor.user_id,
        payload={"revoked_count": len(active)},
    )
    await session.commit()
    return len(active)


async def setup_mfa(session: AsyncSession, actor: Actor) -> tuple[str, str]:
    """Generate and store a pending TOTP secret for the authenticated user."""
    user = await session.scalar(select(User).where(User.id == actor.user_id).with_for_update())
    if user is None:
        raise NotFoundError("User not found.")
    secret = generate_totp_secret()
    user.totp_secret = secret
    user.totp_enabled = False
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.auth.mfa_setup_initiated",
        resource_type="user",
        resource_id=user.id,
    )
    await session.commit()
    return secret, build_otpauth_uri(secret, email=user.email)


async def enable_mfa(session: AsyncSession, actor: Actor, code: str) -> None:
    """Verify a 6-digit TOTP code and activate MFA on the user's account."""
    user = await session.scalar(select(User).where(User.id == actor.user_id).with_for_update())
    if user is None:
        raise NotFoundError("User not found.")
    if not user.totp_secret:
        raise ConflictError("Initiate MFA setup before enabling.")
    if not verify_totp(user.totp_secret, code):
        raise ValidationError("Invalid TOTP verification code.")
    user.totp_enabled = True
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.auth.mfa_enabled",
        resource_type="user",
        resource_id=user.id,
    )
    await session.commit()


async def disable_mfa(session: AsyncSession, actor: Actor, code: str) -> None:
    """Verify a current 6-digit TOTP code and disable MFA on the user's account."""
    user = await session.scalar(select(User).where(User.id == actor.user_id).with_for_update())
    if user is None:
        raise NotFoundError("User not found.")
    if not user.totp_enabled or not user.totp_secret:
        return
    if not verify_totp(user.totp_secret, code):
        raise ValidationError("Invalid TOTP verification code.")
    user.totp_enabled = False
    user.totp_secret = None
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.auth.mfa_disabled",
        resource_type="user",
        resource_id=user.id,
    )
    await session.commit()


async def request_password_reset(
    session: AsyncSession,
    *,
    email: str,
    tenant_slug: str | None = None,
) -> str | None:
    """Create a 30-min single-use password reset token and enqueue Outbox email.

    Returns the raw token for server-side / test inspection only; HTTP route always
    returns generic 202 so account existence is never leaked.
    """
    normalized_email = email.strip().lower()
    tenant_id = await _resolve_login_tenant_id(
        session, email=normalized_email, tenant_slug=tenant_slug
    )
    if tenant_id is None:
        return None
    await set_tenant_context(session, tenant_id)
    user = await session.scalar(
        select(User).where(func.lower(User.email) == normalized_email, User.is_active.is_(True))
    )
    if user is None:
        return None

    raw_token = generate_opaque_token()
    now = datetime.now(UTC)
    prt = PasswordResetToken(
        tenant_id=tenant_id,
        user_id=user.id,
        token_hash=hash_token(raw_token),
        expires_at=now + timedelta(minutes=PASSWORD_RESET_TTL_MINUTES),
    )
    session.add(prt)
    await session.flush()

    await OutboxService.enqueue(
        session,
        tenant_id=tenant_id,
        event_type="email.send",
        idempotency_key=f"pw-reset:{prt.id}",
        payload={
            "to": user.email,
            "subject": "CoreBase Password Reset",
            "body": (
                f"Hello {user.display_name},\n\n"
                f"Use this one-time reset token within {PASSWORD_RESET_TTL_MINUTES} minutes:\n"
                f"{raw_token}\n"
            ),
        },
    )
    AuditService.record(
        session,
        tenant_id=tenant_id,
        actor_id=user.id,
        action="core.auth.password_reset_requested",
        resource_type="user",
        resource_id=user.id,
    )
    await session.commit()
    return raw_token


async def confirm_password_reset(
    session: AsyncSession,
    *,
    token: str,
    new_password: str,
) -> None:
    """Verify a single-use reset token, update password, and revoke all active sessions."""
    t_hash = hash_token(token.strip())
    tenant_id_raw = await session.scalar(
        text("SELECT core_lookup_reset_token_tenant(:token_hash)"),
        {"token_hash": t_hash},
    )
    if tenant_id_raw is None:
        raise UnauthorizedError("Invalid or expired password reset token.")

    tenant_id = tenant_id_raw if isinstance(tenant_id_raw, UUID) else UUID(str(tenant_id_raw))
    await set_tenant_context(session, tenant_id)
    now = datetime.now(UTC)

    prt = await session.scalar(
        select(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == t_hash,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .with_for_update()
    )
    if prt is None:
        raise UnauthorizedError("Invalid or expired password reset token.")

    user = await session.scalar(
        select(User).where(User.id == prt.user_id, User.is_active.is_(True)).with_for_update()
    )
    if user is None:
        raise UnauthorizedError("Invalid or expired password reset token.")

    user.password_hash = await hash_password_async(new_password)
    prt.used_at = now

    # Revoke all existing sessions on password reset
    sessions = list(
        (
            await session.scalars(
                select(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None))
            )
        ).all()
    )
    for s in sessions:
        s.revoked_at = now

    AuditService.record(
        session,
        tenant_id=tenant_id,
        actor_id=user.id,
        action="core.auth.password_reset_confirmed",
        resource_type="user",
        resource_id=user.id,
    )
    await session.commit()


async def purge_expired_sessions(session: AsyncSession, tenant_id: UUID) -> int:
    """Delete expired or revoked sessions older than 7 days for housekeeping."""
    await set_tenant_context(session, tenant_id)
    cutoff = datetime.now(UTC) - timedelta(days=7)
    res = await session.execute(
        delete(Session).where((Session.expires_at < cutoff) | (Session.revoked_at < cutoff))
    )
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0)
