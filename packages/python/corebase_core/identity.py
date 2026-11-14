"""Identity: users, sessions, RBAC — ARCHITECTURE.md §12.2-§12.4, §13.

- Passwords: Argon2id only (never plaintext, never reversible).
- Sessions: server-side records; token = 256-bit random, stored **hashed**
  (SHA-256); httpOnly cookie for web + Bearer header for API/mobile clients —
  the same session primitive serves both (§25: native clients stay possible).
- MFA-readiness: schema carries optional TOTP fields; enrollment enforced by
  policy, not schema (nothing in Phase 1 requires MFA yet).
- RBAC: roles are tenant-scoped; permissions follow the manifest namespace
  convention (module.resource.action); assignment is explicit (INV-13/§43:
  upgrade never auto-grants).
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from .db_base import Base

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)


class User(Base):
    """A human principal belonging to exactly one tenant (Phase 1 model)."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("tenants.id"), nullable=False)
    email: Mapped[str] = mapped_column(String(320))
    display_name: Mapped[str] = mapped_column(String(200))
    #: Argon2id hash — never the password, never reversible.
    password_hash: Mapped[str] = mapped_column(String(256))
    #: Locale is user-level; fiscal localization is company-level (ADR-0008).
    locale: Mapped[str | None] = mapped_column(String(10))
    #: MFA-ready fields (enrollment policy decides enforcement).
    totp_secret_encrypted: Mapped[bytes | None]
    mfa_enrolled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now()
    )

    __table_args__ = (
        # One email per tenant; cross-tenant isolation is RLS's job, not a
        # global unique constraint (which would leak tenant existence).
        # Handled via unique index in migration (tenant_id, email).
    )


class Session(Base):
    """Server-side session; the client holds only the opaque token id."""

    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("tenants.id"), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    #: SHA-256 of the raw token; raw token exists only with the client.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    #: Authentication method used ("password", future: "password+totp", passkey…).
    method: Mapped[str] = mapped_column(String(32), default="password")
    #: SHA-256 of the current web-shell CSRF token (H-02, migration 0005).
    #: Nullable: Bearer-only sessions never need one; the web surface writes
    #: it lazily on first server-rendered form. Raw tokens are never stored.
    csrf_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    @property
    def active(self) -> bool:
        now = datetime.now(UTC).replace(tzinfo=None)
        return self.revoked_at is None and self.expires_at > now


class Role(Base):
    """Tenant-scoped role; permission strings follow §13.2 namespace rules."""

    __tablename__ = "roles"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("tenants.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(500))
    #: System roles (e.g. tenant_admin) are managed by the platform, not users.
    is_system: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now()
    )


class RolePermission(Base):
    """Permission granted to a role — deny-by-default: absence = denied."""

    __tablename__ = "role_permissions"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("tenants.id"), nullable=False)
    role_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("roles.id"), nullable=False)
    permission: Mapped[str] = mapped_column(String(200), nullable=False)


class UserRole(Base):
    """Explicit role assignment (never implicit, never upgrade-auto-granted)."""

    __tablename__ = "user_roles"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("tenants.id"), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    role_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("roles.id"), nullable=False)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now()
    )


def hash_password(password: str) -> str:
    """Argon2id hash (§12.3)."""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Constant-time verification; invalid hash format also returns False."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, ValueError):
        return False


def new_session_token() -> tuple[str, str]:
    """Return (raw_token, token_hash). Raw token is shown to the client once."""
    raw = secrets.token_urlsafe(32)
    return raw, hashlib.sha256(raw.encode()).hexdigest()


def session_expiry(lifetime_minutes: int) -> datetime:
    return datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=lifetime_minutes)


__all__ = [
    "Role",
    "RolePermission",
    "Session",
    "User",
    "UserRole",
    "hash_password",
    "new_session_token",
    "session_expiry",
    "verify_password",
]
