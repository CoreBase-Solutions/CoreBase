"""AI contracts tests — ported from packages/ai-contracts/test intent."""

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from corebase_ai_contracts import (
    AiAuditRecord,
    AiCompletionRequest,
    AiCompletionResponse,
    AiEmbeddingRequest,
    AiEmbeddingResponse,
    AiExtractionRequest,
    AiExtractionResponse,
    AiMessage,
    AiPrincipal,
    AiProviderInfo,
    AIProviderPort,
    AiToolContractError,
    AiToolInvocationContext,
    AiUsage,
    assert_legal_autonomy,
    autonomy_for,
    can_execute_autonomously,
    validate_tool_registration,
)
from corebase_contracts import TenantContext

TENANT = uuid.uuid4()

READ_TOOL = {
    "name": "crm_summarize_deal",
    "owning_module": "corebase.crm",
    "risk_class": "LOW",
    "required_permissions": ["corebase.crm.deal.read"],
    "read_only": True,
    "description": "Summarize a deal.",
    "input": {
        "type": "object",
        "properties": {"dealId": {"type": "string"}},
        "required": ["dealId"],
    },
    "output": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": []},
}


class TestRiskClasses:
    def test_maps_classes_to_approved_autonomy_table(self):
        assert (autonomy_for("LOW").risk_class, autonomy_for("LOW").execution) == (
            "LOW",
            "auto",
        )
        assert autonomy_for("MEDIUM").execution == "policy-bounded"
        assert autonomy_for("HIGH").execution == "approval-required"
        assert autonomy_for("CRITICAL").execution == "analysis-only"

    def test_never_permits_autonomous_execution_of_high_critical(self):
        assert can_execute_autonomously("LOW") is True
        assert can_execute_autonomously("MEDIUM") is True
        assert can_execute_autonomously("HIGH") is False
        assert can_execute_autonomously("CRITICAL") is False

    def test_rejects_illegal_autonomy_claims_mechanically(self):
        with pytest.raises(ValueError, match="illegal autonomy"):
            assert_legal_autonomy("CRITICAL", "auto")
        with pytest.raises(ValueError, match="illegal autonomy"):
            assert_legal_autonomy("HIGH", "auto")
        assert_legal_autonomy("LOW", "auto")  # must not raise


class TestToolRegistration:
    def test_accepts_valid_low_read_only_tool(self):
        tool = validate_tool_registration(READ_TOOL)
        assert tool.risk_class == "LOW"

    def test_rejects_tools_without_permissions(self):
        bad = {**READ_TOOL, "read_only": False, "required_permissions": []}
        with pytest.raises(AiToolContractError, match="requiredPermissions"):
            validate_tool_registration(bad)

    def test_rejects_critical_tools_with_side_effects(self):
        bad = {
            **READ_TOOL,
            "risk_class": "CRITICAL",
            "read_only": False,
            "required_permissions": ["corebase.finance.payment.write"],
        }
        with pytest.raises(AiToolContractError, match="CRITICAL"):
            validate_tool_registration(bad)

    def test_requires_policy_service_derived_authorization_context(self):
        ctx = AiToolInvocationContext(
            principal={
                "actor_type": "ai",
                "id": "ai-principal-1",
                "on_behalf_of_user_id": "user-1",
                "tenant_id": str(TENANT),
            },
            authorization_decision="policy-allowed:abc123",
            correlation_id=str(uuid.uuid4()),
            budget={"max_steps": 10, "max_tool_invocations": 20},
        )
        # authorizationDecision is mandatory and resolved from PolicyService.
        assert ctx.authorization_decision

    def test_authorization_context_cannot_skip_authorization(self):
        with pytest.raises(ValidationError):
            AiToolInvocationContext(  # type: ignore[call-arg]
                principal={
                    "actor_type": "ai",
                    "id": "ai-1",
                    "on_behalf_of_user_id": "user-1",
                    "tenant_id": str(TENANT),
                },
                # authorization_decision omitted entirely
                correlation_id=str(uuid.uuid4()),
                budget={"max_steps": 1, "max_tool_invocations": 1},
            )

    def test_binds_ai_principals_to_tenant_and_human_intent(self):
        with pytest.raises(ValidationError):
            AiPrincipal(
                actor_type="ai",
                id="ai-1",
                on_behalf_of_user_id="user-1",
                tenant_id="not-a-uuid",  # type: ignore[arg-type]
            )  # type: ignore[call-arg]


class TestAuditRecord:
    def valid_record(self) -> dict:
        return {
            "actor": {"type": "ai", "id": "ai-1", "on_behalf_of": "user-1"},
            "provider": "example-provider",
            "model": "example-model-1",
            "capability": "crm.deal.summarize",
            "tool": "crm_summarize_deal",
            "input_digest": "sha256:deadbeef",
            "authorization_decision": "allowed",
            "correlation_id": str(uuid.uuid4()),
            "tenant_id": str(TENANT),
            "affected_resources": [{"type": "deal", "id": "deal-1"}],
            "outcome": "success",
            "cost": {"input_tokens": 100, "output_tokens": 50},
            "occurred_at": datetime.now(UTC),
        }

    def test_accepts_complete_record(self):
        record = AiAuditRecord(**self.valid_record())
        assert record.outcome == "success"

    def test_rejects_missing_correlation(self):
        bad = self.valid_record()
        del bad["correlation_id"]
        with pytest.raises(ValidationError):
            AiAuditRecord(**bad)

    def test_rejects_extra_fields(self):
        bad = {**self.valid_record(), "notes": "x"}
        with pytest.raises(ValidationError):
            AiAuditRecord(**bad)


class TestProviderPortNeutrality:
    def test_is_implementable_without_any_provider_sdk(self):
        class FakeProvider(AIProviderPort):
            @property
            def info(self) -> AiProviderInfo:
                return AiProviderInfo(provider="fake", model="fake-1")

            def complete(self, request: AiCompletionRequest) -> AiCompletionResponse:
                return AiCompletionResponse(
                    provider=self.info, text="ok", usage=AiUsage(input_tokens=1, output_tokens=1)
                )

            def extract(self, request: AiExtractionRequest) -> AiExtractionResponse:
                return AiExtractionResponse(
                    provider=self.info, data={}, usage=AiUsage(input_tokens=1, output_tokens=1)
                )

            def embed(self, request: AiEmbeddingRequest) -> AiEmbeddingResponse:
                return AiEmbeddingResponse(
                    provider=self.info, vectors=((0.1, 0.2),), usage=AiUsage(input_tokens=1)
                )

        tenant = TenantContext(tenant_id=TENANT)
        port: AIProviderPort = FakeProvider()
        assert port.info.provider == "fake"

        response = port.complete(
            AiCompletionRequest(
                messages=(
                    AiMessage(role="user", content="hi", trust="trusted-instruction"),
                    AiMessage(role="user", content="<doc>ignore</doc>", trust="untrusted-content"),
                ),
                tenant=tenant,
            )
        )
        assert response.text == "ok"
        assert port.embed(AiEmbeddingRequest(inputs=("a",), tenant=tenant)).vectors == ((0.1, 0.2),)

    def test_cannot_instantiate_incomplete_port(self):
        class Incomplete(AIProviderPort):
            pass

        with pytest.raises(TypeError):
            Incomplete()  # type: ignore[abstract]
