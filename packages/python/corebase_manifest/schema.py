"""Module Manifest v2 schema — ADR-0004 + ADR-0007, ARCHITECTURE.md §8.3.

Pydantic v2 is the single source of truth (the Zod analogue per ADR-0017).
Phase 0 fixes the contract shape; install/lifecycle tooling is Phase 1.

Semantics preserved from the TypeScript port:
- module names: `corebase.<segment>[.<segment>…]` (§8.3 examples include
  `corebase.core` and `corebase.inventory`, so ≥1 segment after `corebase`);
- permission keys: `module.resource.action` with ≥3 dotted segments (§13.2);
- event names: namespaced `module.aggregate.event` (ADR-0005);
- manifestVersion is the literal 2; semver module version required.
"""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MANIFEST_VERSION = Literal[2]

_NAME_RE = re.compile(r"^corebase\.[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]+)*$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[\w.-]+)?(?:\+[\w.-]+)?$")
_PERMISSION_KEY_RE = re.compile(r"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*){2,}$")
_EVENT_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*){2,}$")
_TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_.-]*$")

ModuleName = Annotated[str, Field(pattern=_NAME_RE.pattern)]
ModuleVersion = Annotated[str, Field(pattern=_SEMVER_RE.pattern)]
#: Semver-ish range strings as used in §8.3 (`^1.0.0`, `>=1.0.0 <2.0.0`).
VersionRange = Annotated[str, Field(min_length=1)]
PermissionKey = Annotated[str, Field(pattern=_PERMISSION_KEY_RE.pattern)]
EventNameLike = Annotated[str, Field(pattern=_EVENT_NAME_RE.pattern)]
AiToolName = Annotated[str, Field(pattern=_TOOL_NAME_RE.pattern)]

PermissionAction = Literal["read", "write", "delete", "approve", "admin"]
RiskClass = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class StrictModel(BaseModel):
    """Base for all manifest models: closed vocabulary, immutable instances."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class PermissionDeclaration(StrictModel):
    """`module.resource.action` naming per §13.2."""

    key: PermissionKey
    resource: str = Field(min_length=1)
    action: PermissionAction


class ConflictDeclaration(StrictModel):
    module: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class AiToolDeclaration(StrictModel):
    """Risk class is declared by the owning module; enforced by the AI runtime (ADR-0011)."""

    name: AiToolName
    risk_class: RiskClass
    #: Permissions checked through PolicyService at execution (INV-05).
    required_permissions: list[str] = Field(min_length=1)
    description: str = Field(min_length=1)


class AutomationTriggerDeclaration(StrictModel):
    """Declared permissions the automation executes with (INV-06)."""

    type: Literal["event", "schedule", "webhook"]
    #: Event name for `event`; cron-ish expression for `schedule`; URL token id for `webhook`.
    ref: str = Field(min_length=1)
    required_permissions: list[str]


class EventsContribution(StrictModel):
    emits: list[EventNameLike] = []
    subscribes: list[EventNameLike] = []


class AiContribution(StrictModel):
    tools: list[AiToolDeclaration] = []


class AutomationContribution(StrictModel):
    triggers: list[AutomationTriggerDeclaration] = []


class UiContribution(StrictModel):
    workspaces: list[str] = []
    navigation: list[str] = []


class Contributes(StrictModel):
    """Contributions are paths or declarative structures consumed by the registry."""

    events: EventsContribution = EventsContribution()
    tasks: list[str] = []
    settings: list[str] = []
    ai: AiContribution = AiContribution()
    automation: AutomationContribution = AutomationContribution()
    localization: list[str] = []
    ui: UiContribution = UiContribution()


class Compatibility(StrictModel):
    #: Oldest and newest platform apiVersion validated.
    validated_api_versions: list[VersionRange] = []


class ManifestV2(StrictModel):
    """Extension-aware module manifest (§8.3), validatable without network or IO."""

    manifest_version: MANIFEST_VERSION = 2
    name: ModuleName
    version: ModuleVersion
    #: Platform API compatibility range.
    api_version: VersionRange
    tier: Literal[
        "platform-core",
        "business-foundation",
        "business-module",
        "industry-pack",
        "country-pack",
        "tenant-customization",
        "marketplace-extension",
    ]
    #: Human name, not the identity.
    display_name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    #: Tier-3 packs classify what they provide (e.g. {"industry": "healthcare"}).
    provides: dict[str, str] = {}
    #: Module dependencies: module name → version range. DAG, no cycles (ADR-0004).
    requires: dict[str, VersionRange] = {}
    conflicts: list[ConflictDeclaration] = []
    permissions: list[PermissionDeclaration] = []
    contributes: Contributes = Contributes()
    #: Migration metadata: directory containing forward-only SQL migrations.
    migrations: str | None = None
    compatibility: Compatibility = Compatibility()


__all__ = [
    "MANIFEST_VERSION",
    "AiToolDeclaration",
    "AutomationContribution",
    "AutomationTriggerDeclaration",
    "Compatibility",
    "ConflictDeclaration",
    "Contributes",
    "EventsContribution",
    "ManifestV2",
    "ModuleName",
    "ModuleVersion",
    "PermissionAction",
    "PermissionDeclaration",
    "RiskClass",
    "UiContribution",
    "VersionRange",
]
