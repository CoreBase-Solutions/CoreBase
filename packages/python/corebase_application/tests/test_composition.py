"""Module selection must not force sibling imports or expose sibling routes."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from corebase_application import MODULE_NAMES, create_application

SOURCE_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("name", MODULE_NAMES)
def test_single_module_has_no_sibling_imports(name):
    # A fresh interpreter catches eager imports hidden by pytest's module cache.
    script = """
import json, sys
from corebase_application import create_application
app = create_application([sys.argv[1]])
print(json.dumps({'imports': list(sys.modules), 'paths': list(app.openapi()['paths'])}))
"""
    result = subprocess.run(
        [sys.executable, "-c", script, name],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "COREBASE_ENV": "test", "PYTHONPATH": str(SOURCE_ROOT)},
    )
    data = json.loads(result.stdout)
    assert any(p.startswith(f"/api/v1/{name}/") for p in data["paths"])
    for sibling in set(MODULE_NAMES) - {name}:
        package = f"corebase_{sibling}" if sibling != "accounting" else "corebase_accounting_core"
        assert package not in data["imports"]
        assert not any(p.startswith(f"/api/v1/{sibling}/") for p in data["paths"])
    assert "/api/v1/foundation/parties" in data["paths"]


def test_empty_selection_is_foundation_only():
    paths = create_application([]).openapi()["paths"]
    assert "/api/v1/foundation/parties" in paths
    assert not any(p.startswith(f"/api/v1/{name}/") for p in paths for name in MODULE_NAMES)


def test_combined_selection():
    paths = create_application(["sales", "inventory"]).openapi()["paths"]
    assert "/api/v1/sales/orders" in paths
    assert "/api/v1/inventory/products" in paths
    assert "/api/v1/purchase/orders" not in paths


@pytest.mark.parametrize("modules", [["unknown"], ["sales", "sales"]])
def test_invalid_selection_fails_at_startup(modules):
    with pytest.raises(ValueError):
        create_application(modules)


@pytest.mark.parametrize(
    "package",
    [
        "corebase_core",
        "corebase_business_foundation",
        "corebase_crm",
        "corebase_sales",
        "corebase_purchase",
        "corebase_inventory",
        "corebase_helpdesk",
        "corebase_accounting_core",
        "corebase_projects",
        "corebase_maintenance",
        "corebase_fleet",
    ],
)
def test_domain_import_does_not_load_http_framework(package):
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import {package}; import sys; assert 'fastapi' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(SOURCE_ROOT)},
    )
    assert result.returncode == 0, result.stderr
