"""Module Manifest v2 tiers — ADR-0007, ARCHITECTURE.md §8.1, ADR-0019.

All tiers use the same module contract; the tier only classifies trust,
lifecycle gating, and which dependencies are legal.

ADR-0019 inserts the Business Foundation tier between Platform Core and
Standard Business Modules: industry-neutral business primitives (Party,
numbering, Unit of Measure, Money persistence) that modules compose but the
Platform Core itself never depends on.
"""

PLATFORM_CORE = "platform-core"
BUSINESS_FOUNDATION = "business-foundation"
BUSINESS_MODULE = "business-module"
INDUSTRY_PACK = "industry-pack"
COUNTRY_PACK = "country-pack"
TENANT_CUSTOMIZATION = "tenant-customization"
MARKETPLACE_EXTENSION = "marketplace-extension"

#: Closed, architecture-defined tier vocabulary (ADR-0007 §8.1, ADR-0019).
EXTENSION_TIERS: tuple[str, ...] = (
    PLATFORM_CORE,
    BUSINESS_FOUNDATION,
    BUSINESS_MODULE,
    INDUSTRY_PACK,
    COUNTRY_PACK,
    TENANT_CUSTOMIZATION,
    MARKETPLACE_EXTENSION,
)

#: Approved dependency direction: an extension may depend on lower tiers only.
#: `platform-core` is the base; `business-foundation` sits directly above it
#: (ADR-0019); `tenant-customization` sits at the top and is Studio metadata
#: in later phases (never code in the monorepo).
_TIER_RANK: dict[str, int] = {
    PLATFORM_CORE: 0,
    BUSINESS_FOUNDATION: 1,
    BUSINESS_MODULE: 2,
    INDUSTRY_PACK: 3,
    COUNTRY_PACK: 3,
    TENANT_CUSTOMIZATION: 5,
    MARKETPLACE_EXTENSION: 6,
}


def is_tier_dependency_allowed(dependent: str, dependency: str) -> bool:
    """True when ``dependent`` may depend on ``dependency`` under ADR-0007."""
    return _TIER_RANK[dependent] > _TIER_RANK[dependency]


__all__ = [
    "BUSINESS_MODULE",
    "COUNTRY_PACK",
    "EXTENSION_TIERS",
    "INDUSTRY_PACK",
    "MARKETPLACE_EXTENSION",
    "PLATFORM_CORE",
    "TENANT_CUSTOMIZATION",
    "is_tier_dependency_allowed",
]
