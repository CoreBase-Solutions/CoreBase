"""Pure-Python RFC 6238 TOTP (2FA) utilities (zero external dependencies)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6


def generate_totp_secret() -> str:
    """Return a 160-bit cryptographically random Base32-encoded TOTP secret."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _normalize_b32(secret: str) -> bytes:
    cleaned = secret.strip().replace(" ", "").upper()
    pad = (-len(cleaned)) % 8
    return base64.b32decode(cleaned + ("=" * pad), casefold=True)


def compute_totp(secret: str, *, for_time: int | None = None, step_offset: int = 0) -> str:
    """Compute a 6-digit RFC 6238 TOTP code for the given Unix timestamp."""
    ts = int(time.time()) if for_time is None else int(for_time)
    counter = (ts // TOTP_PERIOD_SECONDS) + step_offset
    key = _normalize_b32(secret)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (
        10**TOTP_DIGITS
    )
    return f"{code_int:0{TOTP_DIGITS}d}"


def verify_totp(secret: str, code: str, *, window: int = 1, for_time: int | None = None) -> bool:
    """Verify a user-supplied 6-digit TOTP code with ±``window`` step clock skew tolerance."""
    cleaned = code.strip().replace(" ", "")
    if len(cleaned) != TOTP_DIGITS or not cleaned.isdigit():
        return False
    for delta in range(-window, window + 1):
        expected = compute_totp(secret, for_time=for_time, step_offset=delta)
        if hmac.compare_digest(expected, cleaned):
            return True
    return False


def build_otpauth_uri(secret: str, *, email: str, issuer: str = "CoreBase") -> str:
    """Build an ``otpauth://totp/...`` URI compatible with standard authenticator apps."""
    label = quote(f"{issuer}:{email}")
    iss = quote(issuer)
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={iss}"
        f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_PERIOD_SECONDS}"
    )
