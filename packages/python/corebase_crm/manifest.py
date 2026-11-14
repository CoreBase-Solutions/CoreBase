"""CRM module manifest — ADR-0004 §8.3 Manifest v2, tier ``business-module``.

Declared statically so the module lifecycle can register it without any
dynamic loading (INV-20): a first-party module ships its manifest as code.
"""

from typing import Any

CRM_MODULE_NAME = "corebase.crm"
CRM_DISPLAY_NAME = "CoreBase CRM"
CRM_VERSION = "1.0.0"
CRM_API_VERSION = "^1.0.0"

CRM_PERMISSIONS: tuple[dict[str, str], ...] = (
    {"key": "corebase.crm.contact.read", "resource": "contact", "action": "read"},
    {"key": "corebase.crm.contact.manage", "resource": "contact", "action": "write"},
    {"key": "corebase.crm.lead.read", "resource": "lead", "action": "read"},
    {"key": "corebase.crm.lead.manage", "resource": "lead", "action": "write"},
    {"key": "corebase.crm.deal.read", "resource": "deal", "action": "read"},
    {"key": "corebase.crm.deal.manage", "resource": "deal", "action": "write"},
    {"key": "corebase.crm.activity.read", "resource": "activity", "action": "read"},
    {"key": "corebase.crm.activity.manage", "resource": "activity", "action": "write"},
)

CRM_EVENTS: tuple[str, ...] = (
    "crm.lead.created",
    "crm.lead.qualified",
    "crm.lead.disqualified",
    "crm.deal.created",
    "crm.deal.stage.changed",
    "crm.deal.won",
    "crm.deal.lost",
    "crm.activity.logged",
)

CRM_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": CRM_MODULE_NAME,
    "version": CRM_VERSION,
    "api_version": CRM_API_VERSION,
    "tier": "business-module",
    "display_name": CRM_DISPLAY_NAME,
    "description": (
        "Contacts, leads, deals, and activities on top of the Business "
        "Foundation's Party model. §30 Phase 3 (first business module)."
    ),
    "provides": {"module": "crm"},
    "requires": {},
    "conflicts": [],
    "permissions": [dict(p) for p in CRM_PERMISSIONS],
    "contributes": {
        "events": {"emits": list(CRM_EVENTS), "subscribes": []},
        "ui": {"workspaces": ["crm.main"], "navigation": ["crm.contacts", "crm.pipeline"]},
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}

__all__ = [
    "CRM_API_VERSION",
    "CRM_DISPLAY_NAME",
    "CRM_EVENTS",
    "CRM_MANIFEST",
    "CRM_MODULE_NAME",
    "CRM_PERMISSIONS",
    "CRM_VERSION",
]
