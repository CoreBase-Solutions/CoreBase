"""PolicyService proofs — deny-by-default, wildcards, provenance (§53, INV-21)."""

from uuid import uuid4

import pytest

from corebase_contracts import Actor
from corebase_core.policy import PolicyService


def _policy(*permissions: str) -> PolicyService:
    tenant = uuid4()
    role = uuid4()
    return PolicyService(
        actor=Actor(type="user", id="u1"),
        tenant_id=tenant,
        permissions=frozenset(permissions),
        role_map={p: frozenset({role}) for p in permissions},
    )


@pytest.mark.parametrize("grant", ["*", "corebase.sales.order.read"])
def test_module_scope_cannot_be_bypassed_by_role_grant(grant):
    policy = _policy(grant)
    policy.module_permissions = {"corebase.sales": frozenset()}
    assert not policy.check("corebase.sales.order.read").allowed


def test_module_consent_does_not_grant_a_user_permission():
    policy = _policy()
    policy.module_permissions = {"corebase.sales": frozenset({"corebase.sales.order.read"})}
    assert not policy.check("corebase.sales.order.read").allowed


def test_consent_scope_keeps_platform_and_sibling_permissions_independent():
    policy = _policy("*")
    policy.module_permissions = {
        "corebase.sales": frozenset({"corebase.sales.order.read"}),
        "corebase.inventory": frozenset(),
    }
    assert policy.check("corebase.sales.order.read").allowed
    assert not policy.check("corebase.sales.order.manage").allowed
    assert not policy.check("corebase.inventory.catalog.read").allowed
    assert policy.check("corebase.users.read").allowed


class TestDenyByDefault:
    def test_no_permissions_denies_everything(self):
        policy = _policy()
        assert policy.check("corebase.users.read").allowed is False
        assert policy.check("anything.at.all").allowed is False

    def test_unrelated_grant_does_not_authorize(self):
        policy = _policy("corebase.users.read")
        assert policy.check("corebase.users.manage").allowed is False
        assert policy.check("corebase.audit.read").allowed is False

    def test_require_raises_permission_error(self):
        policy = _policy()
        with pytest.raises(PermissionError):
            policy.require("corebase.users.read")

    def test_decision_carries_reason_and_permission(self):
        decision = _policy().check("corebase.users.read")
        assert decision.allowed is False
        assert decision.permission == "corebase.users.read"
        assert decision.reason == "deny-by-default"
        assert decision.granted_by == ()


class TestExplicitGrants:
    def test_exact_grant_allows(self):
        policy = _policy("corebase.users.read")
        decision = policy.check("corebase.users.read")
        assert decision.allowed is True
        assert decision.reason == "explicit grant"
        assert len(decision.granted_by) == 1

    def test_require_returns_decision(self):
        decision = _policy("corebase.audit.read").require("corebase.audit.read")
        assert decision.allowed is True


class TestWildcards:
    def test_tail_wildcard_matches_within_branch(self):
        policy = _policy("corebase.users.*")
        assert policy.check("corebase.users.read").allowed is True
        assert policy.check("corebase.users.manage").allowed is True

    def test_tail_wildcard_never_crosses_dot_boundary(self):
        policy = _policy("corebase.users.*")
        assert policy.check("corebase.usersx.read").allowed is False
        assert policy.check("corebase.audit.read").allowed is False

    def test_wildcard_cannot_match_sibling_branch(self):
        policy = _policy("corebase.users.read.*")
        assert policy.check("corebase.users.read").allowed is False

    def test_tail_wildcard_never_matches_deeper_namespace(self):
        """F-05 least privilege: ``a.b.*`` grants exactly ONE segment beyond
        its prefix — never deeper namespaces (e.g. ``a.b.c.d``)."""
        policy = _policy("corebase.users.*")
        assert policy.check("corebase.users.any.thing").allowed is False
        assert policy.check("corebase.users.any.thing.deep").allowed is False

    def test_global_wildcard_is_intentionally_supported(self):
        """The bare ``*`` grants everything (reserved for platform-operator
        roles) — documented semantics, exercised so the behavior is pinned."""
        policy = _policy("*")
        assert policy.check("corebase.users.read").allowed is True
        assert policy.check("anything.at.all").allowed is True

    def test_provenance_recorded_for_wildcard(self):
        policy = _policy("corebase.users.*")
        decision = policy.check("corebase.users.read")
        assert decision.reason == "wildcard grant"
        assert len(decision.granted_by) == 1
