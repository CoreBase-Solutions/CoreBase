"""AIProviderPort — ADR-0010, ARCHITECTURE.md §14.2.

Provider-neutral abstractions only. No SDK types may leak past this port;
adapters (Phase 9) implement it per provider, selected by configuration.
Phase 0 defines the port; no implementation exists by design.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

from corebase_contracts import TenantContext


@dataclass(frozen=True)
class AiProviderInfo:
    """Identifies which adapter answered a call, for audit (§15.4)."""

    provider: str
    model: str


@dataclass(frozen=True)
class AiMessage:
    """Caller-declared trust origin; untrusted content must be labeled (§15.3)."""

    role: Literal["system", "user", "assistant"]
    content: str
    trust: Literal["trusted-instruction", "untrusted-content"]


@dataclass(frozen=True)
class AiCompletionRequest:
    messages: tuple[AiMessage, ...]
    #: Tenant context for egress-consent and logging; never a data channel.
    tenant: TenantContext
    #: Deterministic outputs for tests/eval; adapters map to provider knobs.
    temperature: float | None = None
    max_output_tokens: int | None = None


@dataclass(frozen=True)
class AiCompletionResponse:
    provider: AiProviderInfo
    text: str
    usage: "AiUsage"


@dataclass(frozen=True)
class AiExtractionRequest:
    input: str
    #: Capability-registry-referenced schema identifier, not an inline schema object.
    schema_ref: str
    tenant: TenantContext


@dataclass(frozen=True)
class AiExtractionResponse:
    provider: AiProviderInfo
    #: Provider-neutral structured output; validated by the caller's schema.
    data: Any
    usage: "AiUsage"


@dataclass(frozen=True)
class AiEmbeddingRequest:
    inputs: tuple[str, ...]
    tenant: TenantContext


@dataclass(frozen=True)
class AiEmbeddingResponse:
    provider: AiProviderInfo
    vectors: tuple[tuple[float, ...], ...]
    usage: "AiUsage"


@dataclass(frozen=True)
class AiUsage:
    input_tokens: int
    output_tokens: int = 0


class AIProviderPort(ABC):
    """The single seam to any LLM provider.

    Implementations are adapters; selection is configuration (§14.3). The port
    is intentionally narrow — Phase 9 extends it via ADR if needed.
    """

    @property
    @abstractmethod
    def info(self) -> AiProviderInfo: ...

    @abstractmethod
    def complete(self, request: AiCompletionRequest) -> AiCompletionResponse: ...

    @abstractmethod
    def extract(self, request: AiExtractionRequest) -> AiExtractionResponse: ...

    @abstractmethod
    def embed(self, request: AiEmbeddingRequest) -> AiEmbeddingResponse: ...


__all__ = [
    "AIProviderPort",
    "AiCompletionRequest",
    "AiCompletionResponse",
    "AiEmbeddingRequest",
    "AiEmbeddingResponse",
    "AiExtractionRequest",
    "AiExtractionResponse",
    "AiMessage",
    "AiProviderInfo",
    "AiUsage",
]
