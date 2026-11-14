"""@corebase/ai-contracts Python port - ADR-0010/0011, ARCHITECTURE.md §14-§15.

Phase 0 delivers AI contracts, boundaries, and security models only:
- risk-based autonomy classes (INV-12), mechanically enforced;
- AIProviderPort (provider-neutral; no SDK types leak past the port);
- AI actor model (AI is an actor, never an administrator - INV-05);
- tool registration schema (tools are the ONLY path from AI to side effects);
- AI audit record schema (§15.4).
"""

from .actor import AiPrincipal
from .audit import AiAffectedResource, AiAuditActor, AiAuditCost, AiAuditRecord
from .provider import (
    AiCompletionRequest,
    AiCompletionResponse,
    AiEmbeddingRequest,
    AiEmbeddingResponse,
    AiExtractionRequest,
    AiExtractionResponse,
    AiMessage,
    AiProviderInfo,
    AIProviderPort,
    AiUsage,
)
from .risk import (
    AI_RISK_CLASSES,
    AiAutonomy,
    AiRiskClass,
    assert_legal_autonomy,
    autonomy_for,
    can_execute_autonomously,
)
from .tools import (
    AiToolContractError,
    AiToolInvocationContext,
    AiToolRegistration,
    StructuredInputSchema,
    validate_tool_registration,
)

__all__ = [
    "AI_RISK_CLASSES",
    "AIProviderPort",
    "AiAffectedResource",
    "AiAuditActor",
    "AiAuditCost",
    "AiAuditRecord",
    "AiAutonomy",
    "AiCompletionRequest",
    "AiCompletionResponse",
    "AiEmbeddingRequest",
    "AiEmbeddingResponse",
    "AiExtractionRequest",
    "AiExtractionResponse",
    "AiMessage",
    "AiPrincipal",
    "AiProviderInfo",
    "AiRiskClass",
    "AiToolContractError",
    "AiToolInvocationContext",
    "AiToolRegistration",
    "AiUsage",
    "StructuredInputSchema",
    "assert_legal_autonomy",
    "autonomy_for",
    "can_execute_autonomously",
    "validate_tool_registration",
]
