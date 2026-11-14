"""Shared password lifecycle. Tokens are hashed, tenant-scoped and single-use."""

import asyncio
import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import PasswordRecoveryDelivery

from .audit import AuditService
from .db import get_session_factory, tenant_session
from .identity import hash_password, verify_password
from .settings import Settings

logger = logging.getLogger("corebase.recovery")


async def resolve_tenant(settings: Settings, slug: str) -> UUID | None:
    async with get_session_factory(settings)() as session:
        row = (
            await session.execute(
                text("SELECT id FROM tenants WHERE slug = :slug AND disabled_at IS NULL"),
                {"slug": slug},
            )
        ).first()
    return UUID(str(row[0])) if row else None


async def request_recovery(
    settings: Settings, slug: str, email: str, delivery: PasswordRecoveryDelivery
) -> None:
    """Runs after the generic HTTP response; no account-existence timing signal."""
    try:
        tenant = await resolve_tenant(settings, slug)
        if tenant is None:
            return
        token = secrets.token_urlsafe(32)
        now = datetime.now(UTC).replace(tzinfo=None)
        async with tenant_session(settings, tenant) as session:
            user = (
                await session.execute(
                    text(
                        "SELECT id FROM users WHERE email = :email AND disabled_at IS NULL "
                        "FOR UPDATE"
                    ),
                    {"email": email},
                )
            ).first()
            if user is None:
                return
            uid = str(user[0])
            recent = (
                await session.execute(
                    text(
                        "SELECT 1 FROM password_reset_tokens WHERE user_id = :uid AND "
                        "created_at > :cutoff LIMIT 1"
                    ),
                    {"uid": uid, "cutoff": now - timedelta(minutes=1)},
                )
            ).first()
            if recent:
                return
            await session.execute(
                text(
                    "UPDATE password_reset_tokens SET used_at = :now WHERE user_id = "
                    ":uid AND used_at IS NULL"
                ),
                {"uid": uid, "now": now},
            )
            await session.execute(
                text(
                    "INSERT INTO password_reset_tokens (tenant_id, user_id, token_hash, "
                    "created_at, expires_at) VALUES (:tid, :uid, :hash, :created, :expires)"
                ),
                {
                    "tid": str(tenant),
                    "uid": uid,
                    "hash": hashlib.sha256(token.encode()).hexdigest(),
                    "created": now,
                    "expires": now + timedelta(minutes=settings.password_reset_minutes),
                },
            )
            await AuditService(session).record(
                tenant_id=tenant,
                actor_type="user",
                actor_id=uid,
                action="corebase.auth.recovery_requested",
                resource_type="user",
                resource_id=uid,
            )
        await asyncio.to_thread(delivery.send, email, token, slug)
    except Exception:
        # SMTP errors can contain recipient/server details. Never log token URLs.
        logger.warning("Account recovery delivery failed; check email configuration")


async def reset_password(settings: Settings, slug: str, token: str, password: str) -> bool:
    tenant = await resolve_tenant(settings, slug)
    if tenant is None:
        return False
    now = datetime.now(UTC).replace(tzinfo=None)
    async with tenant_session(settings, tenant) as session:
        row = (
            await session.execute(
                text(
                    "SELECT r.id, r.user_id FROM password_reset_tokens r JOIN users u ON "
                    "u.id = r.user_id WHERE r.token_hash = :hash AND r.used_at IS NULL "
                    "AND r.expires_at > :now AND u.disabled_at IS NULL FOR UPDATE OF u"
                ),
                {"hash": hashlib.sha256(token.encode()).hexdigest(), "now": now},
            )
        ).first()
        if row is None:
            return False
        # Lock the user before checking/consuming the token, including concurrent resets.
        consumed = await session.execute(
            text(
                "UPDATE password_reset_tokens SET used_at = :now WHERE id = :id AND "
                "used_at IS NULL AND expires_at > :now"
            ),
            {"id": str(row[0]), "now": now},
        )
        if consumed.rowcount != 1:  # type: ignore[attr-defined]
            return False
        uid = str(row[1])
        await session.execute(
            text("UPDATE users SET password_hash = :password WHERE id = :uid"),
            {"password": hash_password(password), "uid": uid},
        )
        await invalidate_credentials(session, uid, now)
        await AuditService(session).record(
            tenant_id=tenant,
            actor_type="user",
            actor_id=uid,
            action="corebase.auth.password_reset",
            resource_type="user",
            resource_id=uid,
        )
    return True


async def invalidate_credentials(session: AsyncSession, uid: str, now: datetime) -> None:
    await session.execute(
        text("UPDATE sessions SET revoked_at = :now WHERE user_id = :uid AND revoked_at IS NULL"),
        {"uid": uid, "now": now},
    )
    await session.execute(
        text(
            "UPDATE password_reset_tokens SET used_at = :now WHERE user_id = "
            ":uid AND used_at IS NULL"
        ),
        {"uid": uid, "now": now},
    )


async def change_password(
    settings: Settings, tenant: UUID, uid: UUID, current: str, new: str
) -> bool:
    async with tenant_session(settings, tenant) as session:
        row = (
            await session.execute(
                text(
                    "SELECT password_hash FROM users WHERE id = :uid AND disabled_at IS "
                    "NULL FOR UPDATE"
                ),
                {"uid": str(uid)},
            )
        ).first()
        if row is None or not verify_password(str(row[0]), current):
            return False
        await session.execute(
            text("UPDATE users SET password_hash = :password WHERE id = :uid"),
            {"password": hash_password(new), "uid": str(uid)},
        )
        await invalidate_credentials(session, str(uid), datetime.now(UTC).replace(tzinfo=None))
        await AuditService(session).record(
            tenant_id=tenant,
            actor_type="user",
            actor_id=str(uid),
            action="corebase.auth.password_changed",
            resource_type="user",
            resource_id=str(uid),
        )
    return True
