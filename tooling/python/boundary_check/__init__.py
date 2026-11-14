"""Boundary checker — INV-01/02/04/11/20 enforcement (ARCHITECTURE.md §3, §27).

Ports the intent of tooling/boundary-checker (referenced-but-never-implemented
in the TypeScript workspace) as an import-graph scanner over the Python
packages. Executed in CI and by the invariant suite as executable proof.

Rules:
- INV-01: Platform Core contains no industry-specific logic — core packages
  must not import pack-style namespaces (`corebase.industry.*`,
  `corebase.localization.*` pack content) or contain country identifiers.
  ADR-0019 additionally bans industry vocabulary in the Business Foundation
  and bans any core/foundation import of `corebase_business_foundation` /
  `corebase_platform` seams in the wrong direction.
- INV-02: no country names/rates/gov endpoints in core code — a literal scan.
- INV-04: no cross-schema/private coupling — modules may not import another
  module's internals; core packages import only top-level sibling contracts
  (never a dotted submodule of ANOTHER core package; a package's own internal
  imports are not coupling). Core→seam imports are banned. The INV-04 rule
  applies to core packages only — test tooling (e.g. the pg_test_harness) is
  white-box by design and may reach core internals.
- INV-11: no ad hoc network egress — core contract code must not import
  network client libraries (httpx/requests/socket/urllib).
- INV-20: no dynamic loading of untrusted runtime code — no
  importlib.import_module on non-literal arguments, no eval/exec/compile.
"""

import ast
from dataclasses import dataclass, field
from pathlib import Path

CORE_PACKAGES: frozenset[str] = frozenset(
    {
        "corebase_contracts",
        "corebase_manifest",
        "corebase_capability_registry",
        "corebase_ai_contracts",
        "corebase_automation_contracts",
        "corebase_localization_contracts",
        "corebase_integration_contracts",
        "corebase_platform",
        # Phase 1 Platform Core (runtime implementation) — scanned with the
        # same core discipline: no industry logic, no network clients, no
        # dynamic execution, no seam self-import (INV-01/02/04/11/20).
        "corebase_core",
    }
)

#: ADR-0019 — the Business Foundation layer: scanned with the SAME discipline
#: as Platform Core (INV-01/02/04/11/20) and additionally subject to the
#: dependency-direction rules below. It may import corebase_core,
#: corebase_contracts, and other sibling contract packages; nothing in the
#: core set may import it, and it must never import module/pack namespaces.
FOUNDATION_PACKAGE: str = "corebase_business_foundation"

# Deployment assembly may connect layers; lower layers may never import it.
COMPOSITION_PACKAGE = "corebase_application"

#: Foundation's legal sibling imports (top-level only — deep imports into
#: siblings remain banned by INV-04).
FOUNDATION_ALLOWED_ROOTS: frozenset[str] = frozenset(
    {"corebase_core", "corebase_contracts", "corebase_manifest", "corebase_capability_registry"}
)

#: INV-01 (ADR-0019) — industry vocabulary that must never appear in the
#: Business Foundation (the foundation is industry-agnostic by design).
INDUSTRY_MARKERS: tuple[str, ...] = (
    "healthcare",
    "patient",
    "clinic",
    "hospital",
    "restaurant",
    "hotel",
    "logistics",
    "shipment",
    "warehouse",
    "manufacturing",
    "school",
    "student",
    "construction",
    "retail",
    "payroll",
)

#: ADR-0004/§6.2 — business modules (tier 3) may depend on the platform seam,
#: the contract packages, and the Business Foundation. They must never import
#: sibling modules' internals (INV-04 deep-import rule covers that) or any
#: higher tier. The list is the module-layer dependency contract.
MODULE_ALLOWED_ROOTS: frozenset[str] = frozenset(
    {
        "corebase_core",
        "corebase_contracts",
        "corebase_manifest",
        "corebase_capability_registry",
        "corebase_ai_contracts",
        "corebase_automation_contracts",
        "corebase_localization_contracts",
        "corebase_integration_contracts",
        "corebase_platform",
        "corebase_business_foundation",
    }
)

#: Registered first-party business modules (tier 3). A module gets the
#: module-layer dependency rules (MODULE_ALLOWED_ROOTS); anything corebase-*
#: that is neither a core package, the foundation, nor a registered module is
#: an UNKNOWN namespace and stays illegal to import from lower layers.
MODULE_PACKAGES: frozenset[str] = frozenset(
    {
        "corebase_crm",
        "corebase_sales",
        "corebase_purchase",
        "corebase_inventory",
        "corebase_integration_runtime",
        "corebase_helpdesk",
        "corebase_accounting_core",
        "corebase_projects",
        "corebase_maintenance",
        "corebase_fleet",
    }
)


def _is_module_package(pkg: str | None) -> bool:
    return pkg is not None and pkg in MODULE_PACKAGES


#: INV-11 — network clients never appear in core/contract code.
NETWORK_MODULES: frozenset[str] = frozenset(
    {"httpx", "requests", "socket", "urllib", "urllib3", "aiohttp", "ftplib", "smtplib"}
)

#: White-box tooling packages allowed to reach into core internals for tests
#: (INV-04 does not apply — they are not platform modules, they verify them).
WHITELIST_TOOLING: frozenset[str] = frozenset({"pg_test_harness"})

#: INV-20 — dynamic code execution is banned outright.
DYNAMIC_EXEC_NAMES: frozenset[str] = frozenset({"eval", "exec", "compile", "__import__"})

#: INV-02 — country identifiers that must never appear in core sources.
COUNTRY_MARKERS: tuple[str, ...] = (
    "azerbaijan",
    "AZN_VAT",
    "de_vat",
    "gov.az",
    "e-taxes.gov",
    "tubitak",
    "bundesanzeiger",
)


@dataclass
class Violation:
    """One boundary violation with location evidence."""

    invariant: str
    file: Path
    message: str

    def __str__(self) -> str:  # pragma: no cover - display only
        return f"[{self.invariant}] {self.file}: {self.message}"


@dataclass
class BoundaryReport:
    violations: list[Violation] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations


def _imports_of(tree: ast.AST) -> list[str]:
    """Return module names imported by an AST (import + from-imports)."""
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


def _root_package(name: str) -> str:
    return name.split(".")[0]


def _is_deep_import(name: str, own_package: str | None) -> bool:
    """True when the import pierces ANOTHER core package's internal structure.

    Top-level sibling imports (``from corebase_contracts import Actor``) are
    the sanctioned seam; ``from corebase_contracts.money import X`` reaches
    into a sibling's internal layout and is INV-04 coupling. A package's own
    internal imports (``corebase_core`` importing ``corebase_core.db_base``)
    are normal Python — not cross-module coupling. Dotted stdlib/3rd-party
    imports (``collections.abc``) are unaffected.
    """
    root = name.split(".")[0]
    if root not in CORE_PACKAGES or "." not in name:
        return False
    return own_package is None or root != own_package


def scan_file(path: Path, *, is_core: bool, pkg: str | None = None) -> list[Violation]:
    """Scan one Python file for boundary violations.

    ``pkg`` is the package identity used for INV-04 (a package's own internal
    imports are not cross-module coupling). Pass ``None`` for out-of-tree files.
    ``is_core`` is True for core packages AND for the Business Foundation —
    the foundation is scanned with the same core discipline (INV-02/11/20,
    ADR-0019); its dependency direction is enforced by the foundation-specific
    import rules below.
    """
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as exc:  # pragma: no cover - defective source would fail CI anyway
        return [Violation("SYNTAX", path, f"unparsable source: {exc}")]

    violations: list[Violation] = []
    source_lower = path.read_text(encoding="utf-8").lower()

    for imported in _imports_of(tree):
        root = _root_package(imported)
        if is_core and root in NETWORK_MODULES:
            violations.append(
                Violation(
                    "INV-11",
                    path,
                    f"core code imports network client '{imported}' — external systems are "
                    "reached only through adapter contracts",
                )
            )
        elif is_core and root == "importlib":
            violations.append(
                Violation(
                    "INV-20",
                    path,
                    f"core code imports importlib ('{imported}') — no dynamic loading of "
                    "runtime code (INV-20)",
                )
            )
        elif root.startswith("corebase") and root != pkg:
            if pkg == COMPOSITION_PACKAGE:
                allowed_root = root in CORE_PACKAGES | MODULE_PACKAGES | {FOUNDATION_PACKAGE}
                layer = "deployment composition"
                rule = "ADR-0027"
            elif _is_module_package(pkg):
                # ADR-0004/§6.2: a business module depends on the platform
                # seam, contract packages, and the Business Foundation —
                # never on sibling modules, never upward.
                allowed_root = root in MODULE_ALLOWED_ROOTS
                layer = "business module"
                rule = "ADR-0004/ADR-0019"
            else:
                # ADR-0019 dependency direction: platform code (core AND the
                # foundation) depends only on the Platform Core and contract
                # packages — never on future module/pack namespaces (any other
                # corebase-rooted import is illegal). Stdlib/third-party
                # imports are unaffected.
                allowed_root = root in FOUNDATION_ALLOWED_ROOTS | {"corebase_platform"}
                layer = "business foundation"
                rule = "ADR-0019"
            if not allowed_root:
                violations.append(
                    Violation(
                        "INV-01",
                        path,
                        f"{layer} imports '{imported}' — lower layers depend only on the "
                        f"sanctioned seams ({rule})",
                    )
                )
            elif "." in imported and pkg != COMPOSITION_PACKAGE:
                # INV-04 for the foundation: sibling-core internals are reached
                # only through the package's top-level public surface.
                violations.append(
                    Violation(
                        "INV-04",
                        path,
                        f"deep import '{imported}' reaches into another core package's "
                        "internals — import the package's top-level public surface only",
                    )
                )

    # INV-04 — Phase 0 import discipline (§3, §6.2):
    # (a) no deep imports into a sibling core package's internal modules;
    # (b) nothing imports the platform seam itself — the seam aggregates the
    #     public surface for FUTURE modules and packs; core packages depend on
    #     contracts directly (the core does not consume its own seam).
    for imported in _imports_of(tree):
        if pkg != COMPOSITION_PACKAGE and _is_deep_import(imported, pkg):
            violations.append(
                Violation(
                    "INV-04",
                    path,
                    f"deep import '{imported}' reaches into another core package's internals — "
                    "import the package's top-level public surface only",
                )
            )
        elif is_core and _root_package(imported) == "corebase_platform":
            violations.append(
                Violation(
                    "INV-04",
                    path,
                    "core code imports the platform seam — the seam exists for future "
                    "modules/packs; core packages depend on contracts directly",
                )
            )

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in DYNAMIC_EXEC_NAMES
        ):
            violations.append(
                Violation(
                    "INV-20",
                    path,
                    f"call to {node.func.id}() — arbitrary runtime code execution is banned",
                )
            )
        if isinstance(node, ast.Attribute) and node.attr == "import_module":
            violations.append(
                Violation(
                    "INV-20",
                    path,
                    "import_module() — no dynamic loading of untrusted runtime code (INV-20)",
                )
            )

    if is_core:
        for marker in COUNTRY_MARKERS:
            # Case-insensitive both ways: a marker like "AZN_VAT" must fire
            # regardless of casing in the source (azn_vat, Azn_Vat, …).
            if marker.lower() in source_lower:
                violations.append(
                    Violation(
                        "INV-02",
                        path,
                        f"country-specific marker '{marker}' found in core code",
                    )
                )

    if pkg == FOUNDATION_PACKAGE:
        for marker in INDUSTRY_MARKERS:
            if marker.lower() in source_lower:
                violations.append(
                    Violation(
                        "INV-01",
                        path,
                        f"industry-specific marker '{marker}' found in business foundation "
                        "code (ADR-0019: the foundation is industry-agnostic)",
                    )
                )

    return violations


def scan_tree(root: Path) -> BoundaryReport:
    """Scan the Python package tree for boundary violations."""
    report = BoundaryReport()
    py_root = root / "packages" / "python"
    tooling_root = root / "tooling" / "python"
    search_roots = [r for r in (py_root, tooling_root) if r.exists()]

    def _identity(path: Path) -> str:
        # Package identity comes from the search root, including nested files
        # in foundation/business packages; a subdirectory is not a new layer.
        for base in search_roots:
            if path.is_relative_to(base):
                return path.relative_to(base).parts[0]
        return path.parent.name

    for base in search_roots:
        for path in sorted(base.rglob("*.py")):
            pkg = _identity(path)
            # ADR-0019: the Business Foundation is scanned with the SAME core
            # discipline (INV-01/02/04/11/20) as the Platform Core packages —
            # it is platform substrate, not a module.
            is_core = pkg in CORE_PACKAGES or pkg == FOUNDATION_PACKAGE
            if "tests" in path.parts:
                # Test files may exercise scanners; they are not runtime code.
                continue
            if pkg in WHITELIST_TOOLING:
                # White-box verification tooling may reach into core internals
                # by design (INV-04 does not govern test harnesses).
                continue
            report.violations.extend(scan_file(path, is_core=is_core, pkg=pkg))

    # INV-01 structural proof: core packages must never import pack namespaces,
    # even if such packages appear later.
    for base in search_roots:
        for path in sorted(base.rglob("*.py")):
            pkg = _identity(path)
            if "tests" in path.parts:
                continue
            if pkg not in CORE_PACKAGES and pkg != FOUNDATION_PACKAGE:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for imported in _imports_of(tree):
                if imported.startswith(("corebase.industry.", "corebase.localization.")):
                    report.violations.append(
                        Violation(
                            "INV-01",
                            path,
                            f"core package imports pack namespace '{imported}'",
                        )
                    )
                if imported == FOUNDATION_PACKAGE or imported.startswith(FOUNDATION_PACKAGE + "."):
                    report.violations.append(
                        Violation(
                            "INV-01",
                            path,
                            "core package imports the business foundation — Platform Core "
                            "never depends on the foundation layer (ADR-0019)",
                        )
                    )
    return report


__all__ = [
    "CORE_PACKAGES",
    "COUNTRY_MARKERS",
    "FOUNDATION_ALLOWED_ROOTS",
    "FOUNDATION_PACKAGE",
    "INDUSTRY_MARKERS",
    "MODULE_ALLOWED_ROOTS",
    "MODULE_PACKAGES",
    "NETWORK_MODULES",
    "BoundaryReport",
    "Violation",
    "scan_file",
    "scan_tree",
]
