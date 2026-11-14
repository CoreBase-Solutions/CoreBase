"""Accounting Core module manifest — ADR-0004 §8.3 Manifest v2, tier ``business-module``.

Statically declared so the module lifecycle can register it without any
dynamic loading (INV-20): a first-party module ships its manifest as code.
"""

from typing import Any

ACCOUNTING_MODULE_NAME = "corebase.accounting"
ACCOUNTING_DISPLAY_NAME = "CoreBase Accounting Core"
ACCOUNTING_VERSION = "1.0.0"
ACCOUNTING_API_VERSION = "^1.0.0"

ACCOUNTING_PERMISSIONS: tuple[dict[str, str], ...] = (
    {"key": "corebase.accounting.accounts.read", "resource": "account", "action": "read"},
    {"key": "corebase.accounting.accounts.manage", "resource": "account", "action": "write"},
    {"key": "corebase.accounting.periods.read", "resource": "period", "action": "read"},
    {"key": "corebase.accounting.periods.manage", "resource": "period", "action": "write"},
    {"key": "corebase.accounting.journals.read", "resource": "journal", "action": "read"},
    {"key": "corebase.accounting.journals.manage", "resource": "journal", "action": "write"},
    {"key": "corebase.accounting.entries.read", "resource": "entry", "action": "read"},
    {"key": "corebase.accounting.entries.create", "resource": "entry", "action": "write"},
    {"key": "corebase.accounting.entries.post", "resource": "entry", "action": "approve"},
    {"key": "corebase.accounting.entries.reverse", "resource": "entry", "action": "write"},
)

ACCOUNTING_EVENTS: tuple[str, ...] = (
    "accounting.journal-entry.created",
    "accounting.journal-entry.posted",
    "accounting.journal-entry.reversed",
    "accounting.period.locked",
    "accounting.period.closed",
)

ACCOUNTING_MANIFEST: dict[str, Any] = {
    "manifest_version": 2,
    "name": ACCOUNTING_MODULE_NAME,
    "version": ACCOUNTING_VERSION,
    "api_version": ACCOUNTING_API_VERSION,
    "tier": "business-module",
    "display_name": ACCOUNTING_DISPLAY_NAME,
    "description": (
        "Multi-tenant General Ledger, Chart of Accounts, Journals, Fiscal Periods, "
        "and Double-Entry Posting Engine with append-only immutable financial integrity."
    ),
    "provides": {"module": "accounting"},
    "requires": {},
    "conflicts": [],
    "permissions": [dict(p) for p in ACCOUNTING_PERMISSIONS],
    "contributes": {
        "events": {"emits": list(ACCOUNTING_EVENTS), "subscribes": []},
        "ui": {
            "workspaces": ["accounting.main"],
            "navigation": [
                "accounting.accounts",
                "accounting.journals",
                "accounting.entries",
                "accounting.fiscal_periods",
            ],
        },
    },
    "compatibility": {"validated_api_versions": ["^1.0.0"]},
}

__all__ = [
    "ACCOUNTING_API_VERSION",
    "ACCOUNTING_DISPLAY_NAME",
    "ACCOUNTING_EVENTS",
    "ACCOUNTING_MANIFEST",
    "ACCOUNTING_MODULE_NAME",
    "ACCOUNTING_PERMISSIONS",
    "ACCOUNTING_VERSION",
]
