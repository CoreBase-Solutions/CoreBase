"""Helpdesk module manifest — ADR-0004 §8.3 Manifest v2, tier ``business-module``.

Declared statically so the module lifecycle can register it without any
dynamic loading (INV-20): a first-party module ships its manifest as code.
"""

from typing import Any

HELPDESK_MODULE_NAME = "corebase.helpdesk"
HELPDESK_DISPLAY_NAME = "CoreBase Helpdesk"
HELPDESK_VERSION = "1.0.0"
HELPDESK_API_VERSION = "^1.0.0"

HELPDESK_PERMISSIONS: tuple[dict[str, str], ...] = (
    {"key": "corebase.helpdesk.ticket.read", "resource": "ticket", "action": "read"},
    {"key": "corebase.helpdesk.ticket.write", "resource": "ticket", "action": "write"},
    {"key": "corebase.helpdesk.ticket.admin", "resource": "ticket", "action": "admin"},
    {"key": "corebase.helpdesk.assignment.write", "resource": "assignment", "action": "write"},
    {"key": "corebase.helpdesk.transition.write", "resource": "transition", "action": "write"},
    {"key": "corebase.helpdesk.message.write", "resource": "message", "action": "write"},
    {"key": "corebase.helpdesk.note.read", "resource": "note", "action": "read"},
    {"key": "corebase.helpdesk.note.write", "resource": "note", "action": "write"},
    {"key": "corebase.helpdesk.team.write", "resource": "team", "action": "write"},
    {"key": "corebase.helpdesk.sla.write", "resource": "sla", "action": "write"},
)

HELPDESK_EVENTS: tuple[str, ...] = (
    "helpdesk.ticket.created",
    "helpdesk.ticket.assigned",
    "helpdesk.ticket.status-changed",
    "helpdesk.ticket.reopened",
    "helpdesk.ticket.message-posted",
)

HELPDESK_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": HELPDESK_MODULE_NAME,
    "version": HELPDESK_VERSION,
    "api_version": HELPDESK_API_VERSION,
    "tier": "business-module",
    "display_name": HELPDESK_DISPLAY_NAME,
    "description": (
        "Multi-tenant Helpdesk and Service Management module: support tickets, teams, "
        "24x7 SLA policies and rules, resolution cycles, and threaded messaging."
    ),
    "provides": {"module": "helpdesk"},
    "requires": {},
    "conflicts": [],
    "permissions": [dict(p) for p in HELPDESK_PERMISSIONS],
    "contributes": {
        "events": {"emits": list(HELPDESK_EVENTS), "subscribes": []},
        "ui": {
            "workspaces": ["helpdesk.main"],
            "navigation": [
                "helpdesk.tickets",
                "helpdesk.teams",
                "helpdesk.sla",
            ],
        },
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}

__all__ = [
    "HELPDESK_API_VERSION",
    "HELPDESK_DISPLAY_NAME",
    "HELPDESK_EVENTS",
    "HELPDESK_MANIFEST",
    "HELPDESK_MODULE_NAME",
    "HELPDESK_PERMISSIONS",
    "HELPDESK_VERSION",
]
