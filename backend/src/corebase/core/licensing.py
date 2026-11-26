"""Operator-signed offline licensing for private client server deployments (Odoo-style)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime

from corebase.core.config import Settings, get_settings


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


def sign_license(
    *,
    customer_name: str,
    licensed_modules: list[str],
    max_users: int,
    expires_at: date | None,
    signing_key: str,
) -> str:
    """Create a compact ``<payload_b64>.<sig_b64>`` HMAC-SHA256 signed license token."""
    payload = {
        "customer_name": customer_name.strip(),
        "licensed_modules": sorted({m.strip().lower() for m in licensed_modules if m.strip()}),
        "max_users": max_users,
        "expires_at": expires_at.isoformat() if expires_at else None,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64_encode(payload_bytes)
    sig = hmac.new(
        signing_key.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{payload_b64}.{_b64_encode(sig)}"


def verify_license(token: str | None, *, settings: Settings | None = None) -> LicenseInfo:
    """Verify an operator-signed license token; allows unrestricted dev/test when unset."""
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
    if len(parts) != 2:
        return LicenseInfo(
            customer_name="Invalid",
            licensed_modules=(),
            max_users=0,
            expires_at=None,
            is_valid=False,
            mode="invalid",
            reason="Malformed license token.",
        )

    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(
        cfg.license_signing_key.get_secret_value().encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    try:
        provided_sig = _b64_decode(sig_b64)
        payload = json.loads(_b64_decode(payload_b64).decode("utf-8"))
    except Exception:
        return LicenseInfo(
            customer_name="Invalid",
            licensed_modules=(),
            max_users=0,
            expires_at=None,
            is_valid=False,
            mode="invalid",
            reason="License payload could not be decoded.",
        )

    if not hmac.compare_digest(expected_sig, provided_sig):
        return LicenseInfo(
            customer_name="Invalid",
            licensed_modules=(),
            max_users=0,
            expires_at=None,
            is_valid=False,
            mode="invalid",
            reason="License signature verification failed.",
        )

    exp_raw = payload.get("expires_at")
    exp_date = date.fromisoformat(exp_raw) if isinstance(exp_raw, str) else None
    today = datetime.now(UTC).date()
    modules = tuple(str(m).lower() for m in payload.get("licensed_modules", []))
    max_users = int(payload.get("max_users", 0))
    customer = str(payload.get("customer_name", "Licensed Client"))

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
