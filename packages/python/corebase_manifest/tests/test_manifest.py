"""Manifest v2 tests — ported from packages/manifest/test/manifest.test.ts intent."""

import pytest

from corebase_manifest import (
    EXTENSION_TIERS,
    ManifestV2,
    check_conflicts,
    check_tier_compatibility,
    detect_cycles,
    is_tier_dependency_allowed,
    topological_order,
    validate_manifest,
)


def base_manifest(**overrides: object) -> dict:
    m = {
        "manifest_version": 2,
        "name": "corebase.crm",
        "version": "1.0.0",
        "api_version": "^1.0.0",
        "tier": "business-module",
        "display_name": "CRM",
        "description": "Standard CRM module (contract test fixture, not a feature).",
    }
    m.update(overrides)
    return m


def validated(list_of_inputs: list[dict]) -> list[ManifestV2]:
    out = []
    for raw in list_of_inputs:
        result = validate_manifest(raw)
        assert result.valid, result.issues
        assert result.manifest is not None
        out.append(result.manifest)
    return out


class TestManifestSchema:
    def test_accepts_valid_minimal_manifest(self):
        result = validate_manifest(base_manifest())
        assert result.valid
        assert result.manifest is not None
        assert result.manifest.contributes.events.emits == []

    def test_accepts_s83_style_rich_manifest(self):
        result = validate_manifest(
            base_manifest(
                name="corebase.industry.healthcare",
                tier="industry-pack",
                provides={"industry": "healthcare"},
                requires={"corebase.core": "^1.0.0", "corebase.inventory": ">=1.0.0 <2.0.0"},
                conflicts=[
                    {"module": "corebase.industry.hotel", "reason": "competing front desks"}
                ],
                permissions=[
                    {
                        "key": "corebase.industry.healthcare.patient.view",
                        "resource": "patient",
                        "action": "read",
                    }
                ],
                contributes={
                    "events": {
                        "emits": ["healthcare.appointment.created"],
                        "subscribes": ["inventory.stock.below.threshold"],
                    },
                    "ai": {
                        "tools": [
                            {
                                "name": "summarize_appointment",
                                "risk_class": "LOW",
                                "required_permissions": [
                                    "corebase.industry.healthcare.patient.view"
                                ],
                                "description": "Summarize an appointment for an authorized user.",
                            }
                        ]
                    },
                    "automation": {
                        "triggers": [
                            {
                                "type": "event",
                                "ref": "inventory.stock.below.threshold",
                                "required_permissions": [],
                            }
                        ]
                    },
                    "ui": {"workspaces": ["healthcare.front-desk"], "navigation": ["healthcare"]},
                },
                migrations="migrations",
            )
        )
        assert result.valid
        assert result.manifest is not None
        assert result.manifest.provides["industry"] == "healthcare"

    def test_rejects_schema_invalid_manifests_with_path_messages(self):
        result = validate_manifest({**base_manifest(), "tier": "not-a-tier"})
        assert not result.valid
        assert result.issues[0].code == "SCHEMA_INVALID"
        assert "tier" in result.issues[0].message

    def test_rejects_manifest_version_other_than_2(self):
        result = validate_manifest({**base_manifest(), "manifest_version": 1})
        assert not result.valid

    def test_rejects_invalid_semver_module_versions(self):
        result = validate_manifest(base_manifest(version="one.two.three"))
        assert not result.valid
        assert result.issues[0].code == "SCHEMA_INVALID"

    def test_enforces_permission_keys_namespaced_by_module_name(self):
        result = validate_manifest(
            base_manifest(
                permissions=[
                    {"key": "other.module.thing.read", "resource": "thing", "action": "read"}
                ]
            )
        )
        assert not result.valid
        assert result.issues[0].code == "PERMISSION_KEY_MISMATCH"

    def test_rejects_self_dependency_and_self_conflict(self):
        self_dep = validate_manifest(base_manifest(requires={"corebase.crm": "^1.0.0"}))
        assert "SELF_DEPENDENCY" in [i.code for i in self_dep.issues]

        self_conflict = validate_manifest(
            base_manifest(conflicts=[{"module": "corebase.crm", "reason": "nonsense"}])
        )
        assert "CONFLICTS_WITH_SELF" in [i.code for i in self_conflict.issues]

    def test_tier_vocabulary_is_closed(self):
        # ADR-0019: business-foundation sits between platform-core and
        # business-module; the vocabulary stays closed and ordered.
        assert EXTENSION_TIERS == (
            "platform-core",
            "business-foundation",
            "business-module",
            "industry-pack",
            "country-pack",
            "tenant-customization",
            "marketplace-extension",
        )


class TestDependencyDag:
    def test_detects_two_module_cycle(self):
        edges = [("a", "b", "^1.0.0"), ("b", "a", "^1.0.0")]
        assert len(detect_cycles(edges)) == 1

    def test_detects_three_module_cycle(self):
        edges = [("a", "b", "^1.0.0"), ("b", "c", "^1.0.0"), ("c", "a", "^1.0.0")]
        cycles = detect_cycles(edges)
        assert len(cycles) == 1
        assert len(cycles[0]) == 3

    def test_accepts_acyclic_dag_and_produces_dependency_first_order(self):
        ordered = topological_order(
            validated(
                [
                    base_manifest(name="corebase.a"),
                    base_manifest(name="corebase.b", requires={"corebase.a": "^1.0.0"}),
                    base_manifest(name="corebase.c", requires={"corebase.b": "^1.0.0"}),
                ]
            )
        )
        assert [m.name for m in ordered] == ["corebase.a", "corebase.b", "corebase.c"]

    def test_throws_on_cyclic_topological_sort(self):
        cyclic = validated(
            [
                base_manifest(name="corebase.a", requires={"corebase.b": "^1.0.0"}),
                base_manifest(name="corebase.b", requires={"corebase.a": "^1.0.0"}),
            ]
        )
        with pytest.raises(ValueError, match="cycle"):
            topological_order(cyclic)

    def test_diamond_dependency_emits_shared_dep_once(self):
        ordered = topological_order(
            validated(
                [
                    base_manifest(name="corebase.a"),
                    base_manifest(name="corebase.b", requires={"corebase.a": "^1.0.0"}),
                    base_manifest(name="corebase.c", requires={"corebase.a": "^1.0.0"}),
                    base_manifest(
                        name="corebase.d",
                        requires={"corebase.b": "^1.0.0", "corebase.c": "^1.0.0"},
                    ),
                ]
            )
        )
        names = [m.name for m in ordered]
        assert names[0] == "corebase.a"
        assert names[-1] == "corebase.d"
        assert len(names) == 4


class TestTierDirection:
    """ADR-0007 dependency direction — the INV-01 direction property."""

    TIERS = {
        "corebase.core": "platform-core",
        "corebase.crm": "business-module",
        "corebase.industry.healthcare": "industry-pack",
        "corebase.localization.de": "country-pack",
    }

    def test_allows_industry_pack_depending_on_business_module(self):
        pack = validated(
            [
                base_manifest(
                    name="corebase.industry.healthcare",
                    tier="industry-pack",
                    requires={"corebase.crm": "^1.0.0"},
                )
            ]
        )
        assert check_tier_compatibility(pack, self.TIERS) == []

    def test_rejects_platform_core_depending_on_business_module(self):
        core = validated(
            [
                base_manifest(
                    name="corebase.core",
                    tier="platform-core",
                    requires={"corebase.crm": "^1.0.0"},
                )
            ]
        )
        assert "TIER_VIOLATION" in [i.code for i in check_tier_compatibility(core, self.TIERS)]

    def test_rejects_business_module_depending_on_industry_pack(self):
        mod = validated(
            [
                base_manifest(
                    name="corebase.weird",
                    tier="business-module",
                    requires={"corebase.industry.healthcare": "^1.0.0"},
                )
            ]
        )
        assert "TIER_VIOLATION" in [i.code for i in check_tier_compatibility(mod, self.TIERS)]

    def test_rejects_industry_pack_depending_on_country_pack(self):
        pack = validated(
            [
                base_manifest(
                    name="corebase.industry.healthcare",
                    tier="industry-pack",
                    requires={"corebase.localization.de": "^1.0.0"},
                )
            ]
        )
        assert "TIER_VIOLATION" in [i.code for i in check_tier_compatibility(pack, self.TIERS)]

    def test_tier_predicate_matches_rank_table(self):
        assert is_tier_dependency_allowed("industry-pack", "business-module")
        assert is_tier_dependency_allowed("marketplace-extension", "platform-core")
        assert not is_tier_dependency_allowed("platform-core", "business-module")
        assert not is_tier_dependency_allowed("country-pack", "industry-pack")

    def test_business_foundation_ranking(self):
        # ADR-0019: modules may depend on the foundation; the foundation may
        # depend on the platform core; the core may NOT depend on the
        # foundation; packs stay orthogonal peers (country ⊄ industry).
        assert is_tier_dependency_allowed("business-module", "business-foundation")
        assert is_tier_dependency_allowed("business-foundation", "platform-core")
        assert is_tier_dependency_allowed("industry-pack", "business-foundation")
        assert not is_tier_dependency_allowed("platform-core", "business-foundation")
        assert not is_tier_dependency_allowed("business-foundation", "business-module")
        assert not is_tier_dependency_allowed("business-foundation", "industry-pack")
        assert not is_tier_dependency_allowed("country-pack", "industry-pack")


class TestConflicts:
    def test_flags_conflict_against_installed_module(self):
        pack = validated(
            [
                base_manifest(
                    name="corebase.industry.hotel",
                    tier="industry-pack",
                    conflicts=[
                        {
                            "module": "corebase.industry.healthcare",
                            "reason": "competing workspaces",
                        }
                    ],
                )
            ]
        )
        issues = check_conflicts(pack, ["corebase.industry.healthcare"])
        assert len(issues) == 1
        assert issues[0].code == "CONFLICT"

    def test_passes_when_no_conflicts_installed(self):
        pack = validated(
            [
                base_manifest(
                    name="corebase.industry.hotel",
                    tier="industry-pack",
                    conflicts=[
                        {
                            "module": "corebase.industry.healthcare",
                            "reason": "competing workspaces",
                        }
                    ],
                )
            ]
        )
        assert check_conflicts(pack, ["corebase.crm"]) == []
