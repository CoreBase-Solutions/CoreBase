"""Capability registry tests — ported from packages/capability-registry/test."""

import pytest

from corebase_capability_registry import (
    CAPABILITY_KINDS,
    REGISTRY_CONTRACT_VERSION,
    AiToolDeclarationView,
    AutomationTriggerView,
    CapabilityRegistry,
    CapabilityRegistryError,
    ManifestCapabilitySurface,
    PermissionDeclarationView,
    registry_from_manifest,
)

FIXTURE = ManifestCapabilitySurface(
    name="corebase.crm",
    permissions=(
        PermissionDeclarationView(key="corebase.crm.deal.read", resource="deal", action="read"),
        PermissionDeclarationView(key="corebase.crm.deal.write", resource="deal", action="write"),
    ),
    ai_tools=(
        AiToolDeclarationView(
            name="crm_summarize_deal",
            risk_class="LOW",
            required_permissions=("corebase.crm.deal.read",),
            description="Summarize a deal for an authorized user.",
        ),
    ),
    automation_triggers=(
        AutomationTriggerView(
            type="event",
            ref="corebase.crm.deal.won",
            required_permissions=("corebase.crm.deal.read",),
        ),
    ),
    ui_workspaces=("crm.pipeline",),
    emits=("corebase.crm.deal.won",),
)


class TestRegistrySkeleton:
    def test_compiles_manifest_contributions_into_entries(self):
        reg = registry_from_manifest(FIXTURE)
        # 2 permissions + 1 ai-tool + 1 automation-trigger + 1 ui-workspace + 1 event
        assert len(reg) == 6
        tool = reg.get("corebase.crm", "ai-tool", "crm_summarize_deal")
        assert tool is not None
        assert tool.declared_permissions == ("corebase.crm.deal.read",)
        assert reg.get("corebase.crm", "event", "corebase.crm.deal.won") is not None

    def test_is_versioned_at_the_contract_level(self):
        reg = registry_from_manifest(FIXTURE)
        entry = reg.list()[0]
        assert entry.version == REGISTRY_CONTRACT_VERSION

    def test_rejects_duplicate_capability_identity(self):
        reg = CapabilityRegistry()
        reg.register(kind="entity", module="corebase.crm", key="deal")
        with pytest.raises(CapabilityRegistryError, match="duplicate"):
            reg.register(kind="entity", module="corebase.crm", key="deal")

    def test_rejects_unknown_kinds_closed_vocabulary(self):
        reg = CapabilityRegistry()
        with pytest.raises(CapabilityRegistryError, match="unknown capability kind"):
            reg.register(kind="wizard", module="corebase.crm", key="x")

    def test_kind_vocabulary_is_closed_and_declared(self):
        assert CAPABILITY_KINDS == (
            "entity",
            "service",
            "event",
            "permission",
            "ai-tool",
            "automation-trigger",
            "ui-workspace",
            "localization-provider",
        )

    def test_scopes_entries_per_tenant(self):
        reg = CapabilityRegistry()
        tool = FIXTURE.ai_tools[0]
        assert tool is not None
        reg.register_ai_tool("corebase.crm", tool, "tenant-a")
        reg.register_ai_tool("corebase.crm", tool, "tenant-b")
        assert len(reg.list(tenant_id="tenant-a")) == 1
        assert len(reg.list(tenant_id="tenant-b")) == 1
        assert len(reg.list(tenant_id="tenant-c")) == 0

    def test_exposes_discovery_only_declared_not_granted_permissions(self):
        reg = registry_from_manifest(FIXTURE)
        for entry in reg.list():
            assert isinstance(entry.declared_permissions, tuple)
            # No authorization method exists on entries or registry by design.
            assert not hasattr(entry, "can")
            assert not hasattr(reg, "can")
            assert not hasattr(reg, "check")

    def test_registers_localization_provider_contributions(self):
        reg = registry_from_manifest(
            ManifestCapabilitySurface(
                name="corebase.localization.example",
                ai_tools=FIXTURE.ai_tools,
                localization_providers=("TaxRuleProvider",),
            )
        )
        assert (
            reg.get("corebase.localization.example", "localization-provider", "TaxRuleProvider")
            is not None
        )
