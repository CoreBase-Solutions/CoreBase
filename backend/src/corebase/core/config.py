"""Runtime configuration loaded from COREBASE_* environment variables."""

from __future__ import annotations

import base64
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DEV_SECRET_KEY = "dev-only-change-me-in-production"
DEFAULT_DEV_LICENSE_SIGNING_KEY = "dev-license-signing-key-change-in-prod"
DEFAULT_DEV_DB_PASSWORD = "corebase_dev"


def _to_psycopg_url(url: str) -> str:
    if url.startswith("postgresql+psycopg://"):
        return url
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    raise ValueError("Database URL must use the postgresql:// scheme.")


def _is_valid_ed25519_key(raw: str | None) -> bool:
    if not raw or not raw.strip():
        return False
    text = raw.strip()
    try:
        pad = "=" * (-len(text) % 4)
        decoded = base64.urlsafe_b64decode(text + pad)
    except Exception:
        return False
    return len(decoded) == 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="COREBASE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["development", "test", "production"] = "development"
    log_level: str = "info"
    modules: list[str] = Field(
        default_factory=lambda: [
            "crm",
            "sales",
            "invoicing",
            "inventory",
            "purchase",
            "accounting",
            "education",
        ]
    )

    database_url: str = "postgresql://corebase_app:corebase_dev@127.0.0.1:5432/corebase"
    # Only required for operator CLIs (alembic, provision_client); omitted from runtime app.env
    database_migrator_url: str | None = (
        "postgresql://corebase_migrator:corebase_dev@127.0.0.1:5432/corebase"
    )
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)

    secret_key: SecretStr = SecretStr(DEFAULT_DEV_SECRET_KEY)
    # Asymmetric Ed25519 public key (base64url, 32 bytes) deployed on client servers.
    license_public_key: str | None = None
    # Legacy symmetric key retained only for operator dev/migration; not accepted in production.
    license_signing_key: SecretStr = SecretStr(DEFAULT_DEV_LICENSE_SIGNING_KEY)
    license_token: str | None = None
    session_ttl_hours: int = Field(default=24, ge=1, le=720)
    session_cookie_name: str = "corebase_session"
    csrf_cookie_name: str = "corebase_csrf"
    cookie_secure: bool = False
    login_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)

    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: str = "noreply@corebase.local"
    smtp_use_tls: bool = True

    storage_driver: Literal["local", "s3"] = "local"
    storage_local_root: str = "./.data/storage"
    web_client_dir: str = "./frontend/dist"

    @property
    def app_sqlalchemy_url(self) -> str:
        return _to_psycopg_url(self.database_url)

    @property
    def migrator_sqlalchemy_url(self) -> str:
        if not self.database_migrator_url:
            raise RuntimeError(
                "COREBASE_DATABASE_MIGRATOR_URL is not configured in this runtime environment."
            )
        return _to_psycopg_url(self.database_migrator_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()


def validate_production_settings(settings: Settings | None = None) -> None:
    """Fail fast in production if insecure dev defaults or missing TLS/license settings remain."""
    cfg = settings or get_settings()
    if cfg.storage_driver != "local":
        raise RuntimeError(
            f"Unsupported COREBASE_STORAGE_DRIVER='{cfg.storage_driver}'. "
            "Only 'local' storage is currently implemented."
        )
    if cfg.env != "production":
        return

    problems: list[str] = []
    sec = cfg.secret_key.get_secret_value()
    if sec == DEFAULT_DEV_SECRET_KEY or len(sec) < 24:
        problems.append("COREBASE_SECRET_KEY must be set to a random secret (>= 24 chars).")
    if not _is_valid_ed25519_key(cfg.license_public_key):
        problems.append(
            "COREBASE_LICENSE_PUBLIC_KEY must be set to a valid 32-byte base64url Ed25519 key."
        )
    if not cfg.cookie_secure:
        problems.append("COREBASE_COOKIE_SECURE must be true in production (HTTPS required).")
    if not cfg.license_token:
        problems.append("COREBASE_LICENSE_TOKEN must be set in production.")

    parsed_app = urlparse(cfg.database_url)
    if not parsed_app.password or parsed_app.password == DEFAULT_DEV_DB_PASSWORD:
        problems.append("COREBASE_DATABASE_URL must not use the default development password.")
    if cfg.database_migrator_url:
        parsed_mig = urlparse(cfg.database_migrator_url)
        if not parsed_mig.password or parsed_mig.password == DEFAULT_DEV_DB_PASSWORD:
            problems.append(
                "COREBASE_DATABASE_MIGRATOR_URL must not use the default development password."
            )

    if problems:
        raise RuntimeError("Invalid production configuration:\n- " + "\n- ".join(problems))
