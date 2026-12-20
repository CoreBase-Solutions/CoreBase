"""Password hashing (Argon2id), opaque session tokens, and CSRF helpers."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

# Precomputed dummy hash used when a login email/tenant does not exist, eliminating
# user-enumeration timing side-channels without blocking the asyncio event loop.
_DUMMY_PASSWORD_HASH = _hasher.hash("corebase-dummy-timing-oracle-mitigation")


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


async def hash_password_async(password: str) -> str:
    """Offload CPU-heavy Argon2id hashing off the FastAPI asyncio event loop."""
    return await asyncio.to_thread(hash_password, password)


async def verify_password_async(password: str, password_hash: str) -> bool:
    """Offload CPU-heavy Argon2id verification off the FastAPI asyncio event loop."""
    return await asyncio.to_thread(verify_password, password, password_hash)


async def verify_dummy_password_async(password: str) -> None:
    """Spend equivalent Argon2id CPU time when a login identifier is unknown."""
    await asyncio.to_thread(verify_password, password, _DUMMY_PASSWORD_HASH)


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def generate_opaque_token() -> str:
    """Generate a 256-bit URL-safe opaque token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Derive a SHA-256 hex digest for server-side token storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
