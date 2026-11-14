"""Behavioral tests for the actor model and TenantContext (INV-14 shapes)."""

import uuid

import pytest
from pydantic import ValidationError

from corebase_contracts import Actor, TenantContext, require_tenant_id

TENANT = uuid.uuid4()
COMPANY = uuid.uuid4()


class TestActor:
    def test_accepts_closed_actor_types(self):
        for t in ("user", "service", "ai", "system"):
            assert Actor(type=t, id="p1").type == t

    def test_rejects_unknown_actor_type(self):
        with pytest.raises(ValidationError):
            Actor(type="robot", id="p1")

    def test_rejects_empty_id(self):
        with pytest.raises(ValidationError):
            Actor(type="user", id="")

    def test_rejects_extra_fields(self):
        with pytest.raises(ValidationError):
            Actor(type="user", id="p1", role="admin")  # type: ignore[call-arg]

    def test_ai_actor_may_carry_on_behalf_of(self):
        actor = Actor(type="ai", id="ai-1", on_behalf_of="user-1")
        assert actor.on_behalf_of == "user-1"

    def test_on_behalf_of_rejects_empty_string(self):
        with pytest.raises(ValidationError):
            Actor(type="ai", id="ai-1", on_behalf_of="")


class TestTenantContext:
    def test_fails_closed_without_tenant(self):
        with pytest.raises(ValidationError):
            TenantContext()  # type: ignore[call-arg]

    def test_rejects_malformed_tenant_id(self):
        with pytest.raises(ValidationError):
            TenantContext(tenant_id="not-a-uuid")  # type: ignore[arg-type]

    def test_carries_company_and_branch_scopes(self):
        ctx = TenantContext(tenant_id=TENANT, company_id=COMPANY)
        assert ctx.company_id == COMPANY
        assert ctx.branch_id is None

    def test_require_tenant_id_returns_the_tenant(self):
        ctx = TenantContext(tenant_id=TENANT)
        assert require_tenant_id(ctx) == TENANT

    def test_context_is_immutable(self):
        ctx = TenantContext(tenant_id=TENANT)
        with pytest.raises(ValidationError):
            ctx.tenant_id = uuid.uuid4()  # type: ignore[misc]
