"""@corebase/manifest Python port — Module Manifest v2 (ADR-0004/0007, §8.3)."""

from .schema import (
    AiToolDeclaration,
    AutomationContribution,
    AutomationTriggerDeclaration,
    Compatibility,
    ConflictDeclaration,
    Contributes,
    EventsContribution,
    ManifestV2,
    PermissionDeclaration,
    UiContribution,
)
from .tiers import (
    BUSINESS_FOUNDATION,
    EXTENSION_TIERS,
    is_tier_dependency_allowed,
)
from .validate import (
    ManifestIssue,
    ValidationResult,
    check_conflicts,
    check_tier_compatibility,
    dependency_edges,
    detect_cycles,
    topological_order,
    validate_manifest,
)

__all__ = [
    "BUSINESS_FOUNDATION",
    "EXTENSION_TIERS",
    "AiToolDeclaration",
    "AutomationContribution",
    "AutomationTriggerDeclaration",
    "Compatibility",
    "ConflictDeclaration",
    "Contributes",
    "EventsContribution",
    "ManifestIssue",
    "ManifestV2",
    "PermissionDeclaration",
    "UiContribution",
    "ValidationResult",
    "check_conflicts",
    "check_tier_compatibility",
    "dependency_edges",
    "detect_cycles",
    "is_tier_dependency_allowed",
    "topological_order",
    "validate_manifest",
]
