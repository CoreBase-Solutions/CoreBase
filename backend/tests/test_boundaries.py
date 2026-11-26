"""Architectural boundary checks enforced automatically on every test run.

Rules (AGENTS.md):
1. corebase.core must never import modules, connectors, localization, or app.
2. corebase.modules.<A> must never import corebase.modules.<B>, connectors, or app.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "corebase"


def _imported_modules(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_core_never_imports_modules_connectors_localization_or_app() -> None:
    forbidden_prefixes = (
        "corebase.modules",
        "corebase.connectors",
        "corebase.localization",
        "corebase.app",
    )
    violations: list[str] = []
    for py_file in (SRC_ROOT / "core").rglob("*.py"):
        for mod in _imported_modules(py_file):
            if mod.startswith(forbidden_prefixes):
                violations.append(f"{py_file.relative_to(SRC_ROOT)} imports {mod}")
    assert violations == [], "\n".join(violations)


def test_business_modules_never_import_siblings_connectors_or_app() -> None:
    modules_dir = SRC_ROOT / "modules"
    violations: list[str] = []
    for mod_dir in sorted(p for p in modules_dir.iterdir() if p.is_dir()):
        own_prefix = f"corebase.modules.{mod_dir.name}"
        for py_file in mod_dir.rglob("*.py"):
            for mod in _imported_modules(py_file):
                if mod.startswith(("corebase.connectors", "corebase.app")):
                    violations.append(f"{py_file.relative_to(SRC_ROOT)} imports {mod}")
                elif mod.startswith("corebase.modules.") and not mod.startswith(own_prefix):
                    violations.append(f"{py_file.relative_to(SRC_ROOT)} imports sibling {mod}")
    assert violations == [], "\n".join(violations)
