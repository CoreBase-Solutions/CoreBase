"""Workflow definition schemas — §16.3 non-negotiables as data shapes.

Definitions are data, versioned; history records the version used. Actions
reference the capability registry (ADR-0009), never module imports; AI-tool
actions remain subject to §15 risk classes; every step carries an explicit
idempotency key (INV-19); executions carry a declared least-privilege actor
re-checked through PolicyService at each execution (INV-06).
"""

import re
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

_WORKFLOW_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+$")
_EVENT_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*){2,}$")

WorkflowName = Annotated[str, Field(pattern=_WORKFLOW_NAME_RE.pattern)]
EventNameLike = Annotated[str, Field(pattern=_EVENT_NAME_RE.pattern)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Budgets(Strict):
    """Loop protection + budgets (§31 risk 5)."""

    max_steps_per_execution: int = Field(ge=1)
    max_executions_per_window: int = Field(ge=1)
    window_seconds: int = Field(ge=1)
    #: Max event-chain depth before loop protection trips.
    max_chain_depth: int = Field(ge=1)


class RetryPolicy(Strict):
    """At-least-once with bounded retries; dead-lettering is a runtime concern (§17.3)."""

    max_attempts: int = Field(ge=1)
    backoff: Literal["fixed", "exponential"]
    initial_delay_seconds: int = Field(ge=0)


class EventTrigger(Strict):
    type: Literal["event"]
    #: Versioned event name per ADR-0005.
    event_name: EventNameLike
    event_version: int = Field(ge=1)


class ScheduleTrigger(Strict):
    type: Literal["schedule"]
    cron: str = Field(min_length=1)


class WebhookTrigger(Strict):
    type: Literal["webhook"]
    subscription_id: str = Field(min_length=1)


TriggerSpec = EventTrigger | ScheduleTrigger | WebhookTrigger


class ConditionSpec(Strict):
    """Declarative condition over the trigger payload; evaluated by the Phase 8 engine."""

    kind: Literal["payload-equals", "payload-matches", "always"]
    left: str | None = None
    right: Any = None


class ServiceAction(Strict):
    type: Literal["service"]
    #: Capability-registry-referenced service (ADR-0009), never a module import.
    capability_ref: str = Field(min_length=1)
    operation: str = Field(min_length=1)
    required_permissions: list[str]


class ApprovalAction(Strict):
    type: Literal["approval"]
    #: Human approval via the Phase 1 platform primitive (ADR-0012).
    policy_ref: str = Field(min_length=1)


class EmitEventAction(Strict):
    type: Literal["emit-event"]
    event_name: EventNameLike


class AiToolAction(Strict):
    type: Literal["ai-tool"]
    #: AI tools as automation actions remain subject to §15 risk classes.
    tool_name: str = Field(min_length=1)
    risk_class: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    required_permissions: list[str]


ActionSpec = ServiceAction | ApprovalAction | EmitEventAction | AiToolAction


class StepSpec(Strict):
    name: str = Field(min_length=1)
    condition: ConditionSpec | None = None
    action: ActionSpec
    #: Explicit idempotency key for this step (INV-19).
    idempotency_key: str = Field(min_length=1)
    #: Dry-run support is part of the contract, not an afterthought (§16.3).
    dry_run_capable: bool = False


class WorkflowDefinition(Strict):
    name: WorkflowName
    version: int = Field(ge=1)
    owning_module: str = Field(min_length=1)
    enabled: bool = True
    #: Declared least-privilege authority for executions (INV-06).
    required_permissions: list[str]
    trigger: TriggerSpec
    steps: list[StepSpec] = Field(min_length=1)
    budgets: Budgets
    retry: RetryPolicy


class AutomationExecutionActor(Strict):
    """Execution identity: declared least-privilege principal (INV-06)."""

    type: Literal["service", "ai"]
    id: str = Field(min_length=1)
    tenant_id: UUID
    company_id: UUID | None = None
    #: The workflow definition version whose permissions were declared.
    definition_version: int = Field(ge=1)
    #: Execution id for idempotency/dedup and audit correlation (INV-19).
    execution_id: UUID
    correlation_id: UUID


__all__ = [
    "ActionSpec",
    "AiToolAction",
    "ApprovalAction",
    "AutomationExecutionActor",
    "Budgets",
    "ConditionSpec",
    "EmitEventAction",
    "EventTrigger",
    "RetryPolicy",
    "ScheduleTrigger",
    "ServiceAction",
    "StepSpec",
    "TriggerSpec",
    "WebhookTrigger",
    "WorkflowDefinition",
]
