"""First-party Projects & Tasks; no CRM/Helpdesk dependency."""

from typing import Any

PROJECTS_MODULE_NAME = "corebase.projects"
PROJECTS_PERMISSIONS = (
    "corebase.projects.project.read",
    "corebase.projects.project.manage",
    "corebase.projects.task.read",
    "corebase.projects.task.manage",
    "corebase.projects.task.comment",
)
PROJECTS_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": PROJECTS_MODULE_NAME,
    "version": "1.0.0",
    "api_version": "^1.0.0",
    "tier": "business-module",
    "display_name": "Projects & Tasks",
    "description": "Projects, task boards, assignments, due dates and comments.",
    "provides": {"module": "projects"},
    "requires": {},
    "conflicts": [],
    "permissions": [
        {
            "key": key,
            "resource": key.split(".")[-2],
            "action": "read" if key.endswith(".read") else "write",
        }
        for key in PROJECTS_PERMISSIONS
    ],
    "contributes": {
        "events": {"emits": [], "subscribes": []},
        "ui": {
            "workspaces": ["projects.main"],
            "navigation": ["projects.projects", "projects.tasks"],
        },
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}
