"""Standalone equipment and corrective maintenance."""

from typing import Any

MAINTENANCE_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": "corebase.maintenance",
    "version": "1.0.0",
    "api_version": "^1.0.0",
    "tier": "business-module",
    "display_name": "Maintenance",
    "description": "Track equipment and corrective maintenance requests.",
    "provides": {"module": "maintenance"},
    "requires": {},
    "conflicts": [],
    "permissions": [
        {"key": "corebase.maintenance.read", "resource": "maintenance", "action": "read"},
        {"key": "corebase.maintenance.manage", "resource": "maintenance", "action": "write"},
    ],
    "contributes": {
        "events": {"emits": [], "subscribes": []},
        "ui": {"workspaces": ["maintenance.main"], "navigation": ["maintenance.requests"]},
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}
