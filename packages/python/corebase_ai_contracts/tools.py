"""AI tool registration schema — ADR-0010/0011, §14.2 (Tool Registry), §15.2.

Tools are the ONLY path from AI to side effects. Design guarantees (INV-05,
INV-12): required_permissions is mandatory; riskClass drives autonomy
mechanically (see risk.py); the invocation contract requires an explicit
PolicyService-derived authorization context, so a future runtime cannot invoke
a tool without passing through PolicyService.
"""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .risk import AiRiskClass

AiToolName = str


class StrictToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StructuredInputSchema(StrictToolModel):
    """JSON-schema-shaped declaration of tool input; provider-neutral."""

    type: Literal["object"]
    properties: dict[str, Any]
    required: list[str] = []


class AiToolRegistration(StrictToolModel):
    name: AiToolName = Field(pattern=r"^[a-z][a-z0-9_]*$")
    owning_module: str = Field(min_length=1)
    risk_class: AiRiskClass
    #: Checked through PolicyService at every invocation (INV-05). Enforced in
    #: validate_tool_registration (which owns the canonical INV-05 error), not
    #: at the schema layer. Read-only tools still declare what they read under.
    required_permissions: list[str]
    read_only: bool
    description: str = Field(min_length=1)
    input: StructuredInputSchema
    #: Tool output contract; execution semantics are forbidden for CRITICAL tools.
    output: StructuredInputSchema


class AiToolInvocationContext(StrictToolModel):
    """Explicit authorization context that MUST accompany any tool invocation.

    ``authorization_decision`` is opaque to this contract and is obtained from
    PolicyService — the contract leaves no path that skips it (INV-05).
    """

    principal: "AiInvocationPrincipal"
    authorization_decision: str = Field(min_length=1)
    #: Approval id when the tool class requires human approval (ADR-0012).
    approval_id: str | None = None
    correlation_id: UUID
    #: Step/loop budgets (§15.3 tool abuse controls).
    budget: "AiInvocationBudget"


class AiInvocationPrincipal(StrictToolModel):
    actor_type: Literal["ai"]
    id: str = Field(min_length=1)
    on_behalf_of_user_id: str = Field(min_length=1)
    tenant_id: UUID
    company_id: UUID | None = None


class AiInvocationBudget(StrictToolModel):
    max_steps: int = Field(ge=1)
    max_tool_invocations: int = Field(ge=1)


class AiToolContractError(ValueError):
    """Raised when a tool registration violates the Phase 0 contract rules."""


def validate_tool_registration(tool: object) -> AiToolRegistration:
    """Validate a tool registration against Phase 0 contract rules.

    Rules preserved from the TypeScript port (INV-05, ADR-0011):
    - every tool declares at least one permission (read-only tools declare the
      permission they read under);
    - CRITICAL tools must be read-only analysis/recommendation tools.
    """
    try:
        parsed = AiToolRegistration.model_validate(tool)
    except Exception as exc:  # narrow: pydantic ValidationError re-wrapped
        raise AiToolContractError(f"invalid tool registration: {exc}") from exc

    if len(parsed.required_permissions) == 0:
        raise AiToolContractError(
            f'tool "{parsed.name}": non-read-only tools must declare requiredPermissions (INV-05)'
        )
    if parsed.risk_class == "CRITICAL" and not parsed.read_only:
        raise AiToolContractError(
            f'tool "{parsed.name}": CRITICAL tools must be read-only analysis/recommendation tools'
        )
    return parsed


__all__ = [
    "AiInvocationBudget",
    "AiInvocationPrincipal",
    "AiToolContractError",
    "AiToolInvocationContext",
    "AiToolName",
    "AiToolRegistration",
    "StructuredInputSchema",
    "validate_tool_registration",
]
