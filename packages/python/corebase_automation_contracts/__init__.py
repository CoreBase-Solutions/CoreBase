"""@corebase/automation-contracts Python port — ARCHITECTURE.md §16, §30/§33.

Phase 0 scope: schemas only. NO rules engine, NO workflow host, NO scheduler,
NO execution. The schemas anticipate idempotency, retries, loop protection,
execution budgets, auditability, and permission-aware execution (INV-06)
without implementing them.
"""

from .workflow import (
    ActionSpec,
    AiToolAction,
    ApprovalAction,
    AutomationExecutionActor,
    ConditionSpec,
    EmitEventAction,
    RetryPolicy,
    ServiceAction,
    StepSpec,
    TriggerSpec,
    WorkflowDefinition,
)

__all__ = [
    "ActionSpec",
    "AiToolAction",
    "ApprovalAction",
    "AutomationExecutionActor",
    "ConditionSpec",
    "EmitEventAction",
    "RetryPolicy",
    "ServiceAction",
    "StepSpec",
    "TriggerSpec",
    "WorkflowDefinition",
]
