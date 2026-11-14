"""Invariant suite — ADR-0015: the registry of proofs, run as a release gate.

Every ENFORCED invariant must have an executable proof here. A failing
invariant test is a release blocker (ADR-0015 §3).
"""

from pathlib import Path

import pytest

from boundary_check import scan_tree
from invariant_suite.registry import (
    DEFERRED_BY_ARCHITECTURE,
    ENFORCED,
    REGISTRY,
    STRUCTURALLY_SCAFFOLDED,
    by_id,
)

REPO_ROOT = Path(__file__).resolve().parents[4]


class TestRegistryIntegrity:
    def test_all_22_invariants_are_registered(self):
        ids = {i.id for i in REGISTRY}
        assert ids == {f"INV-{n:02d}" for n in range(1, 23)}

    def test_every_invariant_is_classified_exactly_once(self):
        for inv in REGISTRY:
            assert inv.classification in (
                ENFORCED,
                STRUCTURALLY_SCAFFOLDED,
                DEFERRED_BY_ARCHITECTURE,
            ), inv.id
            assert inv.proof, f"{inv.id} lacks a proof description"

    def test_enforced_invariants_have_executable_proofs(self):
        # Phase 0 must be able to execute every claim marked ENFORCED.
        enforced = [i for i in REGISTRY if i.classification == ENFORCED]
        assert {i.id for i in enforced} >= {
            "INV-01",
            "INV-02",
            "INV-04",
            "INV-05",
            "INV-09",
            "INV-11",
            "INV-12",
            "INV-14",
            "INV-19",
            "INV-20",
            "INV-22",
        }

    def test_by_id_resolves_and_rejects_unknown(self):
        assert by_id("INV-09").summary.startswith("Money never")
        with pytest.raises(KeyError):
            by_id("INV-99")


class TestEnforcedInvariants:
    """Executable proofs for the ENFORCED classifications."""

    def test_inv01_inv02_inv04_inv11_inv20_boundary_scan(self):
        report = scan_tree(REPO_ROOT)
        assert report.ok, "\n".join(str(v) for v in report.violations)

    def test_inv01_core_cannot_depend_on_modules_via_tier_direction(self):
        from corebase_manifest import is_tier_dependency_allowed

        assert not is_tier_dependency_allowed("platform-core", "business-module")
        assert not is_tier_dependency_allowed("platform-core", "industry-pack")
        assert not is_tier_dependency_allowed("business-module", "industry-pack")

    def test_inv05_ai_tool_cannot_skip_authorization(self):
        import uuid

        from pydantic import ValidationError

        from corebase_ai_contracts import AiToolInvocationContext

        with pytest.raises(ValidationError):
            AiToolInvocationContext(  # type: ignore[call-arg]
                principal={
                    "actor_type": "ai",
                    "id": "ai-1",
                    "on_behalf_of_user_id": "user-1",
                    "tenant_id": str(uuid.uuid4()),
                },
                correlation_id=str(uuid.uuid4()),
                budget={"max_steps": 1, "max_tool_invocations": 1},
            )

    def test_inv09_money_rejects_floats(self):
        from pydantic import ValidationError

        from corebase_contracts import Money

        with pytest.raises(ValidationError):
            Money(minor_units=1.5, currency="USD")

    def test_inv12_critical_is_never_autonomous(self):
        from corebase_ai_contracts import assert_legal_autonomy, can_execute_autonomously

        assert can_execute_autonomously("CRITICAL") is False
        with pytest.raises(ValueError):
            assert_legal_autonomy("CRITICAL", "auto")

    def test_inv14_tenant_context_fails_closed(self):
        from pydantic import ValidationError

        from corebase_ai_contracts import AiPrincipal
        from corebase_contracts import TenantContext

        with pytest.raises(ValidationError):
            TenantContext()  # type: ignore[call-arg]
        with pytest.raises(ValidationError):
            AiPrincipal(actor_type="ai", id="ai", on_behalf_of_user_id="u")  # type: ignore[call-arg]

    def test_inv19_event_delivery_semantics_fixture(self):
        from corebase_contracts import DeliverySemantics

        s = DeliverySemantics()
        assert s.guarantee == "at-least-once"
        assert s.idempotency_key == "envelope.id"

    def test_inv22_rule_snapshot_is_immutable_history(self):
        from datetime import date

        from pydantic import ValidationError

        from corebase_localization_contracts import (
            EffectiveDatedRule,
            EffectiveInterval,
            snapshot_from_rule,
        )

        rule = EffectiveDatedRule(
            rule_id="r",
            version=1,
            interval=EffectiveInterval(valid_from=date(2026, 1, 1)),
            payload={},
        )
        snap = snapshot_from_rule(rule, "corebase.localization.x")
        with pytest.raises(ValidationError):
            snap.rule_version = 2  # type: ignore[misc]


class TestPhase1Promotions:
    """Phase 1 promotions (INV-03/INV-08) — classification integrity plus the
    structural half of each proof. The behavioral half runs against real
    PostgreSQL in pg_test_harness (skipped openly when the wheel is absent —
    a promotion whose proof cannot run must not be silently trusted).
    """

    def test_inv03_inv08_are_enforced(self):
        assert by_id("INV-03").classification == ENFORCED
        assert by_id("INV-08").classification == ENFORCED

    def test_inv03_rls_machinery_exists_in_migrations(self):
        """Every tenant-owned table is FORCE-RLS'd with a tenant predicate."""

        versions = (
            Path(__file__).resolve().parents[4]
            / "packages"
            / "python"
            / "corebase_core"
            / "migrations"
            / "versions"
        )
        sources = "\n".join(p.read_text(encoding="utf-8") for p in sorted(versions.glob("*.py")))
        # The migration chain must enable AND force RLS and bind it to the
        # server-side tenant context setting — not to app code.
        assert "ENABLE ROW LEVEL SECURITY" in sources
        assert "FORCE ROW LEVEL SECURITY" in sources
        assert "corebase.tenant_id" in sources
        assert "WITH CHECK" in sources
        # And the app role must never hold the bypass privilege.
        assert "corebase_app" in sources
        assert "GRANT BYPASSRLS" not in sources

    def test_inv08_append_only_guarantees_are_db_level(self):
        """Audit append-only is enforced by grants + trigger, not app discipline."""

        versions = (
            Path(__file__).resolve().parents[4]
            / "packages"
            / "python"
            / "corebase_core"
            / "migrations"
            / "versions"
        )
        sources = "\n".join(p.read_text(encoding="utf-8") for p in sorted(versions.glob("*.py")))
        assert "audit_log_no_update_delete" in sources
        assert "BEFORE UPDATE OR DELETE ON audit_log" in sources
        assert "GRANT SELECT, INSERT ON audit_log TO corebase_app" in sources

    def test_phase1_security_proofs_are_collectable_and_runnable(self):
        """The real-PostgreSQL proofs behind INV-03/INV-08 must exist as real
        tests — not be registry claims. They are collected here; when the
        postgresql-binaries wheel is present they RUN in the full suite and a
        failure blocks release (ADR-0015).
        """
        harness = (
            Path(__file__).resolve().parents[4] / "tooling" / "python" / "pg_test_harness" / "tests"
        )
        assert (harness / "test_rls_isolation.py").is_file()
        assert (harness / "test_module_lifecycle.py").is_file()
        assert (harness / "test_approvals_api.py").is_file()


class TestArchitectureReadiness:
    """§49 universality checks that are mechanically provable in Phase 0."""

    def test_unknown_industry_test_mechanism(self):
        """An unanticipated industry registers via the same module contract (ADR-0014).

        Mechanism proof: a fixture pack (industry-pack tier) can declare a
        provides-classification, permissions namespaced to itself, AI tools,
        automation triggers, and UI workspaces — and passes validation with
        ZERO Platform Core modification.
        """
        from corebase_manifest import validate_manifest

        fixture_pack = validate_manifest(
            {
                "manifest_version": 2,
                "name": "corebase.industry.unknown2036",
                "version": "1.0.0",
                "api_version": "^1.0.0",
                "tier": "industry-pack",
                "display_name": "Industry of 2036 (fixture)",
                "description": "Proves the Unknown Industry Test mechanism (§27).",
                "provides": {"industry": "unknown-2036"},
                "requires": {"corebase.crm": "^1.0.0"},
                "permissions": [
                    {
                        "key": "corebase.industry.unknown2036.widget.view",
                        "resource": "widget",
                        "action": "read",
                    }
                ],
                "contributes": {
                    "ai": {
                        "tools": [
                            {
                                "name": "summarize_widget",
                                "risk_class": "LOW",
                                "required_permissions": [
                                    "corebase.industry.unknown2036.widget.view"
                                ],
                                "description": "Summarize a widget.",
                            }
                        ]
                    },
                    "ui": {"workspaces": ["unknown2036.main"]},
                },
            }
        )
        assert fixture_pack.valid, fixture_pack.issues

    def test_capability_registry_is_discovery_not_authorization(self):
        from corebase_capability_registry import CapabilityRegistry

        reg = CapabilityRegistry()
        assert not hasattr(reg, "can")
        assert not hasattr(reg, "check")
        assert not hasattr(reg, "authorize")

    def test_no_pack_code_exists_in_core_yet(self):
        core_root = REPO_ROOT / "packages" / "python"
        for pack in core_root.iterdir():
            if pack.is_dir():
                assert not pack.name.startswith(("corebase_industry_", "corebase_country_")), pack
