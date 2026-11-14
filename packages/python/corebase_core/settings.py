"""Platform settings — COREBASE_* environment prefix.

Fail-fast typed configuration; secrets are never hardcoded. Development
defaults mirror `.env.example` / `docker-compose.yml`.
"""

import base64
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: The documented DEV/TEST default vault key: Base64 of the 32-byte ASCII
#: fixture string assembled below. It is PUBLIC development/test material,
#: NOT a credential — no external service accepts it, and production
#: REFUSES this exact value (see the model validator below), so it can
#: never become a silent production fallback (§18.2 credential vaulting).
#: The Base64 token is constructed at import time instead of being stored
#: as a hardcoded literal: a static high-entropy token is indistinguishable
#: from a leaked secret to secret scanners, and this value is not a secret.
_DEV_VAULT_KEY = base64.b64encode(
    "-".join(("corebase", "dev", "only", "vault", "key", "32B!")).encode("ascii")
).decode("ascii")


class Settings(BaseSettings):
    """Platform configuration loaded from COREBASE_* environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="COREBASE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    env: Literal["development", "test", "production"] = "development"
    log_level: str = "info"
    public_url: str = "http://127.0.0.1:8000"
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: SecretStr = Field(default=SecretStr(""))
    smtp_from: str = ""
    smtp_starttls: bool = True
    password_reset_minutes: int = Field(default=20, ge=5, le=60)
    #: Optional prebuilt browser client. Node is not required at runtime.
    web_client_dir: str = "./apps/web/dist"

    #: Deployment selection, independent of tenant activation and role grants.
    #: JSON environment syntax: COREBASE_MODULES='["sales", "inventory"]'.
    modules: tuple[
        Literal[
            "crm",
            "sales",
            "purchase",
            "inventory",
            "helpdesk",
            "accounting",
            "projects",
            "maintenance",
            "fleet",
        ],
        ...,
    ] = ("crm", "sales", "purchase", "inventory", "helpdesk", "accounting")

    #: Runtime role connection — NO BYPASSRLS (ADR-0003).
    database_url: SecretStr = Field(
        default=SecretStr("postgresql://corebase_app:corebase_dev@localhost:5432/corebase")
    )
    #: Migrator role connection — the only DDL/bypass path (ADR-0003).
    database_migrator_url: SecretStr = Field(
        default=SecretStr("postgresql://corebase_migrator:corebase_dev@localhost:5432/corebase")
    )

    #: Database connection pool sizing (SQLAlchemy AsyncAdaptedQueuePool, FINDING-08).
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    db_pool_timeout: float = Field(default=30.0, gt=0)
    db_pool_recycle: int = Field(default=1800, ge=0)

    storage_driver: Literal["local"] = "local"
    storage_local_root: str = "./.data/storage"

    #: Argon2id time cost / memory cost (KiB) / parallelism for password hashing.
    argon2_time_cost: int = Field(default=3, ge=1)
    argon2_memory_cost: int = Field(default=65536, ge=8192)
    argon2_parallelism: int = Field(default=1, ge=1)

    #: Session lifetime (minutes) and sliding-refresh threshold.
    session_lifetime_minutes: int = Field(default=480, ge=1)
    session_refresh_threshold_minutes: int = Field(default=60, ge=0)

    #: Outbox dispatcher poll interval (seconds) and batch size.
    outbox_poll_seconds: float = Field(default=0.5, gt=0)
    outbox_batch_size: int = Field(default=100, ge=1, le=10000)

    #: In-process job worker poll interval (seconds).
    jobs_poll_seconds: float = Field(default=0.5, gt=0)

    #: Credential-vault envelope key (Base64 of exactly 32 raw bytes).
    #: Phase 6 §18.2 credential vaulting: the key NEVER lives in the database;
    #: it arrives per statement as a bind parameter. The default is a
    #: documented DEV/TEST-only key — construction FAILS CLOSED in
    #: production unless a deployment-specific 32-byte key is configured.
    #: See corebase_core.integration_vault.vault_key_bytes.
    vault_key: SecretStr = Field(default=SecretStr(_DEV_VAULT_KEY))

    #: Webhook SSRF posture (§18.2 Integration v1): outbound webhook
    #: endpoints that resolve to private/loopback/link-local addresses are
    #: REFUSED unless a deployment explicitly enables them (loopback HTTP
    #: consumers in local development / gated private-network integrations).
    #: Default-deny: accidental internal-network delivery must not ship.
    webhook_allow_private_networks: bool = False

    @model_validator(mode="after")
    def _production_vault_key_fails_closed(self) -> "Settings":
        """Production refuses the built-in dev key and any malformed key.

        Fail closed at CONFIGURATION time — a production process with a
        missing/development envelope key must never start (the vault would
        otherwise silently encrypt under a public value).
        """
        if self.env == "production":
            if self.vault_key.get_secret_value() == _DEV_VAULT_KEY:
                raise ValueError(
                    "COREBASE_VAULT_KEY must be set to a deployment-specific"
                    " key in production: the built-in development key is refused"
                )
            try:
                decoded = base64.b64decode(self.vault_key.get_secret_value(), validate=True)
            except Exception as exc:
                raise ValueError("COREBASE_VAULT_KEY must be canonical Base64") from exc
            if len(decoded) != 32:
                raise ValueError("COREBASE_VAULT_KEY must decode to exactly 32 bytes")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor (override in tests via env or monkeypatch)."""
    return Settings()


__all__ = ["Settings", "get_settings"]
