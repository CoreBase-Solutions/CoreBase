"""@corebase/integration-contracts Python implementation — §18.2, Phase 0 scope.

Webhook and connector port schemas only — no real connectors, no network code
(INV-11: external systems are reached only through adapter contracts).
Credential references are vault references, NEVER plaintext secrets.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

#: HMAC-SHA256 signing per §18.2; delivery is at-least-once with retries.
WebhookEventType = str


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CredentialRef(Strict):
    """A vault reference — plaintext secrets never enter domain contracts (§18.2)."""

    vault_path: str = Field(min_length=1)
    #: Optional key id for rotated credential sets (audit trail).
    key_id: str | None = None

    @field_validator("vault_path")
    @classmethod
    def _reject_lookalike_secrets(cls, v: str) -> str:
        lowered = v.lower()
        if lowered.startswith(("sk-", "pk_", "-----begin")):
            raise ValueError("vault_path must be a vault reference, not an embedded secret")
        if "://" in v and not lowered.startswith("vault://"):
            # e.g. https://user:secret@host — connection strings never belong here
            raise ValueError("vault_path must be a vault reference, not a connection URL")
        return v


class WebhookSubscription(Strict):
    """Tenant-registered webhook endpoint (§18.2)."""

    id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    endpoint_url: str = Field(min_length=1)
    #: Filtered event delivery over the outbox plane (§17.4).
    event_filters: list[str] = Field(min_length=1)
    #: HMAC-SHA256 signing secret lives in the vault, referenced here.
    signing_credential: CredentialRef
    #: Retry policy with backoff; delivery log enables replay (§18.2).
    max_retries: int = Field(ge=0, default=5)
    active: bool = True


class WebhookDeliveryAttempt(Strict):
    """One delivery attempt — the delivery log is the replay source (§18.2)."""

    subscription_id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    attempt: int = Field(ge=1)
    outcome: Literal["delivered", "failed", "exhausted"]
    #: HMAC-SHA256 signature sent with the payload (hex).
    signature: str | None = None
    response_status: int | None = Field(default=None, ge=100, le=599)


class ConnectorPermission(Strict):
    """A permission a connector declares; executions are audited (§18.2)."""

    key: str = Field(min_length=1)
    action: Literal["read", "write", "delete", "approve", "admin"]


class ConnectorDescriptor(Strict):
    """ConnectorPort contract shape (§18.2) — config + credential refs only.

    Config schema is declarative (JSON-schema-shaped). Adapters implement
    behavior; descriptors are what the registry/manifests carry in Phase 0.
    """

    connector_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    #: Config schema (JSON-schema-shaped), validated at configuration time.
    config_schema: dict[str, Any]
    #: Credential references — never embedded secrets.
    credential_refs: list[CredentialRef] = []
    #: Declared permissions; executions run through PolicyService like any actor.
    declared_permissions: list[ConnectorPermission] = []
    #: Health-check and rate-limit profile names (registry references).
    health_check: str | None = None
    rate_limit_profile: str | None = None

    @field_validator("config_schema")
    @classmethod
    def _config_schema_must_be_object_schema(cls, v: dict[str, Any]) -> dict[str, Any]:
        if v.get("type") != "object":
            raise ValueError("config_schema must be a JSON-schema object shape")
        return v


__all__ = [
    "ConnectorDescriptor",
    "ConnectorPermission",
    "CredentialRef",
    "WebhookDeliveryAttempt",
    "WebhookSubscription",
]
