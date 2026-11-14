"""Integration contract tests — §18.2 shapes; INV-11 no ad hoc network code."""

import pytest
from pydantic import ValidationError

from corebase_integration_contracts import (
    ConnectorDescriptor,
    CredentialRef,
    WebhookDeliveryAttempt,
    WebhookSubscription,
)


class TestCredentialRefs:
    def test_accepts_vault_reference(self):
        ref = CredentialRef(vault_path="vault://corebase/connectors/az_bank/hmac")
        assert ref.vault_path.startswith("vault://")

    def test_rejects_embedded_secrets(self):
        with pytest.raises(ValidationError):
            CredentialRef(vault_path="sk-live-abc123")
        with pytest.raises(ValidationError):
            CredentialRef(vault_path="-----BEGIN RSA PRIVATE KEY-----")

    def test_domain_contracts_carry_no_plaintext_secret_field(self):
        fields = CredentialRef.model_fields
        assert "secret" not in fields
        assert "token" not in fields


class TestWebhookSubscription:
    def subscription_kwargs(self) -> dict:
        return {
            "id": "wh-1",
            "tenant_id": "tenant-a",
            "endpoint_url": "https://customer.example.com/hooks/corebase",
            "event_filters": ["crm.deal.won"],
            "signing_credential": {"vault_path": "vault://corebase/webhooks/wh-1"},
        }

    def test_accepts_valid_subscription(self):
        sub = WebhookSubscription(**self.subscription_kwargs())
        assert sub.max_retries == 5  # default per §18.2 retry/backoff posture
        assert sub.active is True

    def test_requires_at_least_one_event_filter(self):
        kw = self.subscription_kwargs()
        kw["event_filters"] = []
        with pytest.raises(ValidationError):
            WebhookSubscription(**kw)

    def test_delivery_attempts_log_signature_and_status(self):
        attempt = WebhookDeliveryAttempt(
            subscription_id="wh-1",
            event_id="evt-1",
            attempt=1,
            outcome="delivered",
            signature="a" * 64,
            response_status=200,
        )
        assert attempt.outcome == "delivered"
        with pytest.raises(ValidationError):
            WebhookDeliveryAttempt(
                subscription_id="wh-1", event_id="evt-1", attempt=0, outcome="failed"
            )


class TestConnectorDescriptor:
    def test_accepts_declarative_connector(self):
        descriptor = ConnectorDescriptor(
            connector_id="az-bank-statement",
            display_name="AZ Bank Statements",
            config_schema={
                "type": "object",
                "properties": {"account_id": {"type": "string"}},
                "required": ["account_id"],
            },
            credential_refs=[{"vault_path": "vault://corebase/connectors/az_bank/oauth"}],
            declared_permissions=[{"key": "corebase.banking.statements.read", "action": "read"}],
            rate_limit_profile="banking-default",
        )
        assert descriptor.declared_permissions[0].key == "corebase.banking.statements.read"  # type: ignore[index]

    def test_rejects_non_object_config_schema(self):
        with pytest.raises(ValidationError):
            ConnectorDescriptor(
                connector_id="x",
                display_name="X",
                config_schema={"type": "string"},
            )

    def test_connector_declares_permissions_rather_than_bypassing_policy(self):
        """§18.2: connectors declare permissions; executions are audited (INV-11)."""
        d = ConnectorDescriptor(
            connector_id="c",
            display_name="C",
            config_schema={"type": "object", "properties": {}},
            declared_permissions=[{"key": "corebase.crm.deal.read", "action": "read"}],
        )
        assert d.declared_permissions  # non-empty declaration surface exists
