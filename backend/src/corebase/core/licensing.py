"""Operator-signed offline licensing (Ed25519 asymmetric) for private client servers.

The operator keeps the Ed25519 private key offline and signs client tokens
(``v2.<payload_b64>.<sig_b64>``). Client servers only receive the Ed25519 public key
(``COREBASE_LICENSE_PUBLIC_KEY``) and the signed token (``COREBASE_LICENSE_TOKEN``),
so root access to a client server cannot forge new licenses.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

from corebase.core.config import Settings, get_settings

TOKEN_VERSION = "v2"


@dataclass(frozen=True, slots=True)
class LicenseInfo:
    customer_name: str
    licensed_modules: tuple[str, ...]
    max_users: int
    expires_at: date | None
    is_valid: bool
    mode: str  # "licensed" | "development" | "invalid" | "expired"
    reason: str | None = None


def _b64_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _invalid(reason: str) -> LicenseInfo:
    return LicenseInfo(
        customer_name="Invalid",
        licensed_modules=(),
        max_users=0,
        expires_at=None,
        is_valid=False,
        mode="invalid",
        reason=reason,
    )


def generate_license_keypair() -> tuple[str, str]:
    """Generate a fresh Ed25519 ``(private_key_b64, public_key_b64)`` keypair."""
    priv = Ed25519PrivateKey.generate()
    priv_bytes = priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    pub_bytes = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return _b64_encode(priv_bytes), _b64_encode(pub_bytes)


def sign_license(
    *,
    customer_name: str,
    licensed_modules: list[str],
    max_users: int,
    expires_at: date | None,
    private_key: str,
) -> str:
    """Create a compact ``v2.<payload_b64>.<sig_b64>`` Ed25519-signed license token."""
    raw_priv = _b64_decode(private_key.strip())
    if len(raw_priv) != 32:
        raise ValueError("Ed25519 private key must decode to 32 bytes.")
    key = Ed25519PrivateKey.from_private_bytes(raw_priv)

    payload = {
        "customer_name": customer_name.strip(),
        "licensed_modules": sorted({m.strip().lower() for m in licensed_modules if m.strip()}),
        "max_users": max_users,
        "expires_at": expires_at.isoformat() if expires_at else None,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64_encode(payload_bytes)
    signing_input = f"{TOKEN_VERSION}.{payload_b64}".encode("ascii")
    sig = key.sign(signing_input)
    return f"{TOKEN_VERSION}.{payload_b64}.{_b64_encode(sig)}"


def verify_license(token: str | None, *, settings: Settings | None = None) -> LicenseInfo:
    """Verify an Ed25519 operator-signed license token; unrestricted in dev/test when unset."""
    cfg = settings or get_settings()
    if not token:
        if cfg.env in ("development", "test"):
            return LicenseInfo(
                customer_name="Development Instance",
                licensed_modules=tuple(sorted({m.strip().lower() for m in cfg.modules})),
                max_users=100,
                expires_at=None,
                is_valid=True,
                mode="development",
            )
        return LicenseInfo(
            customer_name="Unlicensed",
            licensed_modules=(),
            max_users=0,
            expires_at=None,
            is_valid=False,
            mode="invalid",
            reason="COREBASE_LICENSE_TOKEN is required in production.",
        )

    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_VERSION:
        return _invalid("Malformed or unsupported license token format (expected Ed25519 v2).")

    version, payload_b64, sig_b64 = parts
    pub_raw = (cfg.license_public_key or "").strip()
    if not pub_raw:
        return _invalid("COREBASE_LICENSE_PUBLIC_KEY is not configured.")

    try:
        pub_bytes = _b64_decode(pub_raw)
        if len(pub_bytes) != 32:
            return _invalid("Invalid COREBASE_LICENSE_PUBLIC_KEY length.")
        pub_key = Ed25519PublicKey.from_public_bytes(pub_bytes)
        provided_sig = _b64_decode(sig_b64)
        pub_key.verify(provided_sig, f"{version}.{payload_b64}".encode("ascii"))
    except (InvalidSignature, ValueError):
        return _invalid("License signature verification failed.")
    except Exception:
        return _invalid("License signature verification failed.")

    try:
        payload = json.loads(_b64_decode(payload_b64).decode("utf-8"))
        if not isinstance(payload, dict):
            return _invalid("License payload must be a JSON object.")
        raw_mods = payload.get("licensed_modules", [])
        if not isinstance(raw_mods, list) or not all(isinstance(m, str) for m in raw_mods):
            return _invalid("License licensed_modules must be a list of strings.")
        exp_raw = payload.get("expires_at")
        if exp_raw is not None and not isinstance(exp_raw, str):
            return _invalid("License expires_at must be an ISO date string or null.")
        exp_date = date.fromisoformat(exp_raw) if isinstance(exp_raw, str) else None
        raw_max_users = payload.get("max_users", 0)
        if isinstance(raw_max_users, bool) or not isinstance(raw_max_users, int):
            return _invalid("License max_users must be an integer.")
        max_users = raw_max_users
        customer = str(payload.get("customer_name") or "Licensed Client")
        modules = tuple(sorted({m.strip().lower() for m in raw_mods if m.strip()}))
    except Exception:
        return _invalid("License payload could not be decoded.")

    today = datetime.now(UTC).date()
    if exp_date is not None and exp_date < today:
        return LicenseInfo(
            customer_name=customer,
            licensed_modules=modules,
            max_users=max_users,
            expires_at=exp_date,
            is_valid=False,
            mode="expired",
            reason=f"License expired on {exp_date.isoformat()}.",
        )

    return LicenseInfo(
        customer_name=customer,
        licensed_modules=modules,
        max_users=max_users,
        expires_at=exp_date,
        is_valid=True,
        mode="licensed",
    )


def current_license(settings: Settings | None = None) -> LicenseInfo:
    cfg = settings or get_settings()
    return verify_license(cfg.license_token, settings=cfg)
