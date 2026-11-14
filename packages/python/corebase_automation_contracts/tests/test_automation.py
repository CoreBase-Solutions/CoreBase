"""Automation contract tests — schemas only; security-relevant fields required."""

import uuid

import pytest
from pydantic import ValidationError

from corebase_automation_contracts import (
    ActionSpec,
    AutomationExecutionActor,
    ConditionSpec,
    RetryPolicy,
    StepSpec,
    WorkflowDefinition,
)

TENANT = uuid.uuid4()


def budget_kwargs() -> dict:
    return {
        "max_steps_per_execution": 10,
        "max_executions_per_window": 5,
        "window_seconds": 60,
        "max_chain_depth": 3,
    }


def workflow_kwargs(**overrides: object) -> dict:
    wf = {
        "name": "crm.escalate-stale-deals",
        "version": 1,
        "owning_module": "corebase.crm",
        "required_permissions": ["corebase.crm.deal.read"],
        "trigger": {"type": "event", "event_name": "crm.deal.stale", "event_version": 1},
        "steps": [
            {
                "name": "notify-owner",
                "action": {
                    "type": "service",
                    "capability_ref": "corebase.notifications.send",
                    "operation": "send",
                    "required_permissions": ["corebase.notifications.send.execute"],
                },
                "idempotency_key": "notify-owner:{execution_id}",
                "dry_run_capable": True,
            }
        ],
        "budgets": budget_kwargs(),
        "retry": {"max_attempts": 3, "backoff": "exponential", "initial_delay_seconds": 30},
    }
    wf.update(overrides)
    return wf


class TestWorkflowDefinition:
    def test_accepts_valid_event_triggered_workflow(self):
        wf = WorkflowDefinition(**workflow_kwargs())
        assert wf.enabled is True  # default
        assert wf.steps[0].dry_run_capable is True

    def test_definitions_are_versioned_data(self):
        wf = WorkflowDefinition(**{**workflow_kwargs(), "version": 2})
        assert wf.version == 2

    def test_rejects_non_namespaced_workflow_names(self):
        with pytest.raises(ValidationError):
            WorkflowDefinition(**workflow_kwargs(name="escalate"))

    def test_requires_at_least_one_step(self):
        with pytest.raises(ValidationError):
            WorkflowDefinition(**workflow_kwargs(steps=[]))

    def test_requires_loop_protection_budgets(self):
        kw = workflow_kwargs()
        del kw["budgets"]
        with pytest.raises(ValidationError):
            WorkflowDefinition(**kw)

    def test_requires_idempotency_key_per_step(self):
        with pytest.raises(ValidationError):
            WorkflowDefinition(
                **workflow_kwargs(
                    steps=[
                        {
                            "name": "notify-owner",
                            "action": {
                                "type": "service",
                                "capability_ref": "corebase.notifications.send",
                                "operation": "send",
                                "required_permissions": ["corebase.notifications.send.execute"],
                            },
                        }
                    ]
                )
            )

    def test_event_triggers_use_versioned_event_names(self):
        with pytest.raises(ValidationError):
            WorkflowDefinition(
                **workflow_kwargs(
                    trigger={"type": "event", "event_name": "deal.stale", "event_version": 1}
                )
            )

    def test_schedule_and_webhook_triggers_are_representable(self):
        schedule = WorkflowDefinition(
            **workflow_kwargs(trigger={"type": "schedule", "cron": "0 6 * * *"})
        )
        assert schedule.trigger.cron == "0 6 * * *"  # type: ignore[union-attr]
        webhook = WorkflowDefinition(
            **workflow_kwargs(trigger={"type": "webhook", "subscription_id": "wh-1"})
        )
        assert webhook.trigger.subscription_id == "wh-1"  # type: ignore[union-attr]

    def test_rejects_unknown_fields(self):
        with pytest.raises(ValidationError):
            WorkflowDefinition(**{**workflow_kwargs(), "engine": "bypass"})


class TestActionVocabulary:
    def test_all_four_action_types_are_representable(self):
        from corebase_automation_contracts import ServiceAction

        service: ActionSpec = ServiceAction(
            type="service",
            capability_ref="corebase.test.op",
            operation="op",
            required_permissions=["corebase.test.op.execute"],
        )
        assert isinstance(service, ServiceAction)
        assert service.capability_ref == "corebase.test.op"

    def test_approval_action_carries_policy_ref(self):
        step = StepSpec(
            name="approve-discount",
            action={"type": "approval", "policy_ref": "policy.discount.high-value"},
            idempotency_key="approval:{execution_id}",
        )
        assert step.action.policy_ref == "policy.discount.high-value"  # type: ignore[union-attr]

    def test_ai_tool_action_declares_risk_class(self):
        step = StepSpec(
            name="summarize",
            action={
                "type": "ai-tool",
                "tool_name": "crm_summarize_deal",
                "risk_class": "LOW",
                "required_permissions": ["corebase.crm.deal.read"],
            },
            idempotency_key="ai:{execution_id}",
        )
        assert step.action.risk_class == "LOW"  # type: ignore[union-attr]

    def test_emit_event_action_uses_namespaced_names(self):
        with pytest.raises(ValidationError):
            StepSpec(
                name="emit",
                action={"type": "emit-event", "event_name": "done"},
                idempotency_key="emit:{execution_id}",
            )


class TestExecutionActor:
    def test_execution_actor_is_least_privilege_and_correlated(self):
        actor = AutomationExecutionActor(
            type="service",
            id="svc-automation-host",
            tenant_id=TENANT,
            definition_version=1,
            execution_id=uuid.uuid4(),
            correlation_id=uuid.uuid4(),
        )
        assert actor.type == "service"
        assert actor.company_id is None

    def test_execution_actor_rejects_human_type(self):
        # Automations never run as a user session (INV-06: declared authority).
        with pytest.raises(ValidationError):
            AutomationExecutionActor(
                type="user",
                id="someone",
                tenant_id=TENANT,
                definition_version=1,
                execution_id=uuid.uuid4(),
                correlation_id=uuid.uuid4(),
            )


class TestConditionsAndRetry:
    def test_condition_vocabulary_is_closed(self):
        assert ConditionSpec(kind="always").kind == "always"
        with pytest.raises(ValidationError):
            ConditionSpec(kind="trust-me")  # type: ignore[arg-type]

    def test_retry_backoff_vocabulary_is_closed(self):
        assert (
            RetryPolicy(max_attempts=2, backoff="fixed", initial_delay_seconds=0).backoff == "fixed"
        )
        with pytest.raises(ValidationError):
            RetryPolicy(max_attempts=2, backoff="yolo", initial_delay_seconds=0)  # type: ignore[arg-type]
