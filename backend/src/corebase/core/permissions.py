"""Core platform permission definitions."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PermissionDef:
    key: str
    module: str
    description: str


CORE_PERMISSIONS: tuple[PermissionDef, ...] = (
    PermissionDef("core.company.read", "core", "View legal companies and branches"),
    PermissionDef("core.company.write", "core", "Create and update legal companies and branches"),
    PermissionDef("core.party.read", "core", "View shared parties (customers, vendors, contacts)"),
    PermissionDef("core.party.write", "core", "Create and update shared parties"),
    PermissionDef("core.user.read", "core", "View tenant users and roles"),
    PermissionDef("core.user.write", "core", "Manage tenant users and role assignments"),
    PermissionDef("core.module.manage", "core", "Enable, disable, and consent to tenant modules"),
    PermissionDef("core.audit.read", "core", "View tenant audit log"),
    PermissionDef("core.approval.read", "core", "View approval requests"),
    PermissionDef("core.approval.request", "core", "Request approval for protected actions"),
    PermissionDef("core.approval.decide", "core", "Approve or reject pending approval requests"),
)

CORE_PERMISSION_KEYS: frozenset[str] = frozenset(p.key for p in CORE_PERMISSIONS)
