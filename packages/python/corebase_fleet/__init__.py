"""Independent vehicle and odometer records."""

from typing import Any

FLEET_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": "corebase.fleet",
    "version": "1.0.0",
    "api_version": "^1.0.0",
    "tier": "business-module",
    "display_name": "Fleet",
    "description": "Track vehicles and odometer readings.",
    "provides": {"module": "fleet"},
    "requires": {},
    "conflicts": [],
    "permissions": [
        {"key": "corebase.fleet.read", "resource": "fleet", "action": "read"},
        {"key": "corebase.fleet.manage", "resource": "fleet", "action": "write"},
    ],
    "contributes": {
        "events": {"emits": [], "subscribes": []},
        "ui": {"workspaces": ["fleet.main"], "navigation": ["fleet.vehicles"]},
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}
