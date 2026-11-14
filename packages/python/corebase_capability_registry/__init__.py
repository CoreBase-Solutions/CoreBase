"""Capability registry skeleton — ADR-0009, ARCHITECTURE.md §8.5.

Registry mechanics/contracts only. Consumers (AI, automation, integration,
UI, Studio) are later phases; Phase 0 proves that module contributions
compile into a machine-readable, versioned, tenant-aware catalog.

CRITICAL (ADR-0009 + §15): capability metadata is DISCOVERY metadata.
It must never grant authorization — PolicyService remains the single
authorization choke point (INV-21). The registry therefore stores
permission *declarations* only and exposes no can()/check() surface.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

REGISTRY_CONTRACT_VERSION = 1

#: Categories of capability entries, mirroring ADR-0009's list.
CAPABILITY_KINDS: tuple[str, ...] = (
    "entity",
    "service",
    "event",
    "permission",
    "ai-tool",
    "automation-trigger",
    "ui-workspace",
    "localization-provider",
)


class CapabilityRegistryError(ValueError):
    """Raised for invalid registrations (unknown kind, duplicate identity)."""


@dataclass(frozen=True)
class CapabilityEntry:
    """One discoverable capability contributed by a module.

    ``declared_permissions`` are declarations, never grants (INV-21).
    """

    kind: str
    module: str
    key: str
    declared_permissions: tuple[str, ...]
    version: int = REGISTRY_CONTRACT_VERSION
    #: Tenant this registration belongs to; None = module catalog (pre-install).
    tenant_id: str | None = None

    @property
    def id(self) -> str:
        """Stable identity: module::kind::key within its scope (catalog or tenant)."""
        return f"{self.module}::{self.kind}::{self.key}::{self.tenant_id or 'catalog'}"


@dataclass(frozen=True)
class PermissionDeclarationView:
    """Minimal permission-declaration surface the registry compiles from."""

    key: str
    resource: str
    action: str


@dataclass(frozen=True)
class AiToolDeclarationView:
    name: str
    risk_class: str
    required_permissions: tuple[str, ...]
    description: str


@dataclass(frozen=True)
class AutomationTriggerView:
    type: str
    ref: str
    required_permissions: tuple[str, ...]


@dataclass(frozen=True)
class ManifestCapabilitySurface:
    """The manifest surface the registry compiles from (subset of ManifestV2)."""

    name: str
    permissions: tuple[PermissionDeclarationView, ...] = ()
    ai_tools: tuple[AiToolDeclarationView, ...] = ()
    automation_triggers: tuple[AutomationTriggerView, ...] = ()
    ui_workspaces: tuple[str, ...] = ()
    emits: tuple[str, ...] = ()
    localization_providers: tuple[str, ...] = ()
    #: ADR-0009: registry quality is load-bearing; compilation must be explicit.
    _unused: None = field(default=None, repr=False, compare=False)


class CapabilityRegistry:
    """In-memory, insertion-stable catalog with per-tenant scoping (ADR-0009)."""

    def __init__(self) -> None:
        self._entries: dict[str, CapabilityEntry] = {}

    def register(
        self,
        *,
        kind: str,
        module: str,
        key: str,
        declared_permissions: Iterable[str] = (),
        tenant_id: str | None = None,
        version: int = REGISTRY_CONTRACT_VERSION,
    ) -> CapabilityEntry:
        """Register a capability within its scope (tenant or module catalog)."""
        if kind not in CAPABILITY_KINDS:
            raise CapabilityRegistryError(f"unknown capability kind: {kind!r}")
        entry = CapabilityEntry(
            kind=kind,
            module=module,
            key=key,
            declared_permissions=tuple(declared_permissions),
            version=version,
            tenant_id=tenant_id,
        )
        if entry.id in self._entries:
            raise CapabilityRegistryError(f"duplicate capability: {entry.id}")
        self._entries[entry.id] = entry
        return entry

    def register_permissions(
        self, module: str, permissions: Iterable[PermissionDeclarationView]
    ) -> None:
        """Register all permission declarations of a manifest-consumed module."""
        for p in permissions:
            self.register(kind="permission", module=module, key=p.key, declared_permissions=[p.key])

    def register_ai_tool(
        self, module: str, tool: AiToolDeclarationView, tenant_id: str | None = None
    ) -> CapabilityEntry:
        """Register an AI tool declaration (risk-classed; execution path is Phase 9)."""
        return self.register(
            kind="ai-tool",
            module=module,
            key=tool.name,
            declared_permissions=tool.required_permissions,
            tenant_id=tenant_id,
        )

    def list(
        self,
        *,
        kind: str | None = None,
        module: str | None = None,
        tenant_id: str | None = None,
    ) -> list[CapabilityEntry]:
        """List entries, optionally filtered. Ordering is insertion-stable."""
        return [
            e
            for e in self._entries.values()
            if (kind is None or e.kind == kind)
            and (module is None or e.module == module)
            and (tenant_id is None or e.tenant_id == tenant_id)
        ]

    def get(
        self, module: str, kind: str, key: str, tenant_id: str | None = None
    ) -> CapabilityEntry | None:
        """Look up an entry in the catalog scope, or a tenant scope when given."""
        entry_id = f"{module}::{kind}::{key}::{tenant_id or 'catalog'}"
        return self._entries.get(entry_id)

    def __len__(self) -> int:
        return len(self._entries)


def registry_from_manifest(manifest: ManifestCapabilitySurface) -> CapabilityRegistry:
    """Build a registry seeded from one module's manifest contributions."""
    registry = CapabilityRegistry()
    registry.register_permissions(manifest.name, manifest.permissions)
    for tool in manifest.ai_tools:
        registry.register_ai_tool(manifest.name, tool)
    for trigger in manifest.automation_triggers:
        registry.register(
            kind="automation-trigger",
            module=manifest.name,
            key=f"{trigger.type}:{trigger.ref}",
            declared_permissions=trigger.required_permissions,
        )
    for ws in manifest.ui_workspaces:
        registry.register(kind="ui-workspace", module=manifest.name, key=ws)
    for ev in manifest.emits:
        registry.register(kind="event", module=manifest.name, key=ev)
    for loc in manifest.localization_providers:
        registry.register(kind="localization-provider", module=manifest.name, key=loc)
    return registry


__all__ = [
    "CAPABILITY_KINDS",
    "REGISTRY_CONTRACT_VERSION",
    "AiToolDeclarationView",
    "AutomationTriggerView",
    "CapabilityEntry",
    "CapabilityRegistry",
    "CapabilityRegistryError",
    "ManifestCapabilitySurface",
    "PermissionDeclarationView",
    "registry_from_manifest",
]
