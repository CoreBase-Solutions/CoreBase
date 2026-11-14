"""Event envelope behavioral tests — ADR-0005 §17.2, INV-19 semantics."""

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from corebase_contracts import Actor, DeliverySemantics, EventEnvelope, make_envelope

TENANT = uuid.uuid4()
USER = Actor(type="user", id="user-1")


def valid_envelope_kwargs() -> dict:
    return dict(
        id=uuid.uuid4(),
        name="crm.deal.won",
        version=1,
        tenant_id=TENANT,
        actor=USER,
        payload={"dealId": "d-1"},
        correlation_id=uuid.uuid4(),
        occurred_at=datetime.now(UTC),
    )


class TestEnvelope:
    def test_accepts_architecture_example_name(self):
        env = EventEnvelope(**valid_envelope_kwargs())
        assert env.name == "crm.deal.won"
        assert env.version == 1

    def test_rejects_non_namespaced_event_names(self):
        for bad in ("deal-won", "crm.deal", "CRM.DEAL.WON", "crm..deal.won"):
            with pytest.raises(ValidationError):
                EventEnvelope(**{**valid_envelope_kwargs(), "name": bad})

    def test_rejects_missing_correlation_id(self):
        kwargs = valid_envelope_kwargs()
        del kwargs["correlation_id"]
        with pytest.raises(ValidationError):
            EventEnvelope(**kwargs)

    def test_rejects_non_positive_version(self):
        with pytest.raises(ValidationError):
            EventEnvelope(**{**valid_envelope_kwargs(), "version": 0})

    def test_rejects_unknown_fields(self):
        with pytest.raises(ValidationError):
            EventEnvelope(**{**valid_envelope_kwargs(), "extra": 1})

    def test_company_scope_optional_but_strongly_typed(self):
        env = EventEnvelope(**{**valid_envelope_kwargs(), "company_id": uuid.uuid4()})
        assert env.company_id is not None
        with pytest.raises(ValidationError):
            EventEnvelope(**{**valid_envelope_kwargs(), "company_id": "x"})

    def test_envelope_is_immutable(self):
        env = EventEnvelope(**valid_envelope_kwargs())
        with pytest.raises(ValidationError):
            env.tenant_id = uuid.uuid4()  # type: ignore[misc]

    def test_occurred_at_requires_datetime(self):
        with pytest.raises(ValidationError):
            EventEnvelope(**{**valid_envelope_kwargs(), "occurred_at": "2026-09-18"})


class TestDeliverySemantics:
    def test_encodes_at_least_once_idempotency(self):
        s = DeliverySemantics()
        assert s.guarantee == "at-least-once"
        assert s.idempotency_key == "envelope.id"
        assert s.global_ordering is False


class TestMakeEnvelopeHelper:
    def test_fills_ids_and_timestamp(self):
        env = make_envelope(
            name="inventory.stock.below.threshold", tenant_id=TENANT, actor=USER, payload={}
        )
        assert isinstance(env.id, uuid.UUID)
        assert isinstance(env.correlation_id, uuid.UUID)
        assert env.occurred_at.tzinfo is not None

    def test_validates_event_name(self):
        with pytest.raises(ValidationError):
            make_envelope(name="not-namespaced", tenant_id=TENANT, actor=USER, payload={})
