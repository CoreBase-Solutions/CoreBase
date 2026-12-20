"""Authentication service: Argon2id login, opaque sessions, CSRF, and logout."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.config import Settings, get_settings
from corebase.core.db import set_tenant_context
from corebase.core.errors import UnauthorizedError
from corebase.core.models import Session, Tenant, User
from corebase.core.policy import Actor
from corebase.core.security import (
    generate_opaque_token,
    hash_password_async,
    hash_token,
    password_needs_rehash,
    verify_dummy_password_async,
    verify_password_async,
)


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
    settings: Settings | None = None,
) -> tuple[Actor, str, str]:
    """Authenticate a user, create an opaque session, and audit the login."""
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
