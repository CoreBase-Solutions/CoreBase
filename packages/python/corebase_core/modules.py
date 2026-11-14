"""Module registry & lifecycle — ARCHITECTURE.md §8, ADR-0004, INV-13.

Distinct lifecycle states (§32 — never one boolean):
    registered → available → [entitled*] → installed → enabled
    (*commercial entitlement is OUT of Phase 1 scope and is NOT authorization.)

Permission consent (INV-13): a module's declared permissions are granted to
platform roles ONLY through an explicit, tenant-scoped, authorization-checked,
audited consent act. Install/enable never bypasses PolicyService.
"""

from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditService
from .policy import PolicyService

#: Lifecycle states (explicit, ordered; transitions validated below).
REGISTERED = "registered"
AVAILABLE = "available"
INSTALLED = "installed"
ENABLED = "enabled"
DISABLED = "disabled"

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    REGISTERED: frozenset({AVAILABLE}),
    AVAILABLE: frozenset({INSTALLED}),
    INSTALLED: frozenset({ENABLED}),
    ENABLED: frozenset({DISABLED}),
    DISABLED: frozenset({ENABLED, INSTALLED}),
}


class LifecycleError(Exception):
    """Raised on illegal lifecycle transitions or missing preconditions."""


class ModuleRecord:
    """Row projection of ``modules`` (kept as a lightweight dataclass)."""

    __slots__ = (
        "consented_permissions",
        "id",
        "manifest",
        "name",
        "state",
        "tenant_id",
        "tier",
        "version",
    )

    def __init__(
        self,
        *,
        id: UUID,
        tenant_id: UUID,
        name: str,
        version: str,
        tier: str,
        manifest: dict[str, Any],
        state: str,
        consented_permissions: list[str],
    ) -> None:
        self.id = id
        self.tenant_id = tenant_id
        self.name = name
        self.version = version
        self.tier = tier
        self.manifest = manifest
        self.state = state
        self.consented_permissions = consented_permissions


def _validate_manifest(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate against Manifest v2; returns the validated model dump."""
    from corebase_manifest import validate_manifest  # late import, no cycle

    result = validate_manifest(raw)
    if not result.valid or result.manifest is None:
        codes = [i.code for i in result.issues]
        raise LifecycleError(f"invalid manifest: {codes}")
    return result.manifest.model_dump(mode="json")


class ModuleRegistry:
    """Tenant-scoped module registry + lifecycle + consent (all audited)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def register(
        self,
        *,
        tenant_id: UUID,
        manifest: dict[str, Any],
        audit: AuditService | None = None,
        actor: dict[str, str] | None = None,
    ) -> ModuleRecord:
        """Register a module manifest for a tenant (state=registered).

        Registration is a meaningful administrative/supply-chain act and is
        audited when the caller supplies the choke point (INV-08 parity with
        install/enable/disable/consent).
        """
        validated = _validate_manifest(manifest)
        module_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO modules (id, tenant_id, name, version, tier, manifest, state,"
                " consented_permissions)"
                " VALUES (:id, :tenant_id, :name, :version, :tier,"
                " CAST(:manifest AS jsonb), :state, CAST(:consents AS jsonb))"
            ),
            {
                "id": str(module_id),
                "tenant_id": str(tenant_id),
                "name": validated["name"],
                "version": validated["version"],
                "tier": validated["tier"],
                "manifest": _dump_json(validated),
                "state": REGISTERED,
                "consents": _dump_json([]),
            },
        )
        record = ModuleRecord(
            id=module_id,
            tenant_id=tenant_id,
            name=validated["name"],
            version=validated["version"],
            tier=validated["tier"],
            manifest=validated,
            state=REGISTERED,
            consented_permissions=[],
        )
        if audit is not None and actor is not None:
            await audit.record(
                tenant_id=tenant_id,
                actor_type=actor["type"],
                actor_id=actor["id"],
                action="corebase.audit.module_registered",
                resource_type="module",
                resource_id=record.name,
                context={"version": record.version, "tier": record.tier},
            )
        return record

    async def get(self, tenant_id: UUID, name: str) -> ModuleRecord | None:
        rows = await self._session.execute(
            text(
                "SELECT id, name, version, tier, manifest, state, consented_permissions"
                " FROM modules WHERE tenant_id = :tid AND name = :name"
            ),
            {"tid": str(tenant_id), "name": name},
        )
        row = rows.first()
        if row is None:
            return None
        return ModuleRecord(
            id=row[0],
            tenant_id=tenant_id,
            name=row[1],
            version=row[2],
            tier=row[3],
            manifest=row[4],
            state=row[5],
            consented_permissions=list(row[6] or []),
        )

    async def _transition(self, rec: ModuleRecord, target: str) -> None:
        if target not in ALLOWED_TRANSITIONS[rec.state]:
            raise LifecycleError(f"illegal transition {rec.state} -> {target}")
        result = await self._session.execute(
            text(
                "UPDATE modules SET state = :state WHERE id = :id"
                " AND tenant_id = :tid AND state = :previous RETURNING id"
            ),
            {
                "state": target,
                "id": str(rec.id),
                "tid": str(rec.tenant_id),
                "previous": rec.state,
            },
        )
        if result.first() is None:
            raise LifecycleError("module state changed concurrently; refresh and retry")
        rec.state = target

    # -- lifecycle ---------------------------------------------------------

    async def make_available(
        self,
        tenant_id: UUID,
        name: str,
        *,
        policy: PolicyService,
        audit: AuditService,
        actor: dict[str, str],
    ) -> None:
        """registered → available (requires platform admin permission; audited)."""
        policy.require("corebase.modules.lifecycle.manage")
        rec = await self._require(tenant_id, name)
        await self._transition(rec, AVAILABLE)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor["type"],
            actor_id=actor["id"],
            action="corebase.audit.module_made_available",
            resource_type="module",
            resource_id=rec.name,
        )

    async def install(
        self,
        tenant_id: UUID,
        name: str,
        *,
        policy: PolicyService,
        audit: AuditService,
        actor: dict[str, str],
    ) -> None:
        """available → installed. Does NOT grant any permissions (§32)."""
        policy.require("corebase.modules.lifecycle.manage")
        rec = await self._require(tenant_id, name)
        await self._transition(rec, INSTALLED)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor["type"],
            actor_id=actor["id"],
            action="corebase.audit.module_installed",
            resource_type="module",
            resource_id=rec.name,
        )

    async def enable(
        self,
        tenant_id: UUID,
        name: str,
        *,
        policy: PolicyService,
        audit: AuditService,
        actor: dict[str, str],
    ) -> None:
        """installed → enabled (consent must already be recorded)."""
        policy.require("corebase.modules.lifecycle.manage")
        rec = await self._require(tenant_id, name)
        declared = {p["key"] for p in rec.manifest.get("permissions", [])}
        if declared and not declared.intersection(rec.consented_permissions):
            raise LifecycleError(
                "enable requires recorded permission consent (INV-13) — call grant_consent first"
            )
        await self._transition(rec, ENABLED)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor["type"],
            actor_id=actor["id"],
            action="corebase.audit.module_enabled",
            resource_type="module",
            resource_id=rec.name,
        )

    async def disable(
        self,
        tenant_id: UUID,
        name: str,
        *,
        policy: PolicyService,
        audit: AuditService,
        actor: dict[str, str],
    ) -> None:
        """enabled → disabled (no consent change; permissions may be revoked
        separately via revoke_consent)."""
        policy.require("corebase.modules.lifecycle.manage")
        rec = await self._require(tenant_id, name)
        await self._transition(rec, DISABLED)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor["type"],
            actor_id=actor["id"],
            action="corebase.audit.module_disabled",
            resource_type="module",
            resource_id=rec.name,
        )

    # -- permission consent (INV-13) ----------------------------------------

    async def grant_consent(
        self,
        tenant_id: UUID,
        name: str,
        permissions: list[str],
        *,
        policy: PolicyService,
        audit: AuditService,
        actor: dict[str, str],
    ) -> list[str]:
        """Explicitly consent to a module's declared permissions.

        Only permissions **declared in the manifest** may be consented; the
        act is authorization-checked (corebase.modules.consent.grant) and
        audited. Consent alone grants nothing to any *user* — it records the
        module's permitted capability scope (INV-13/§55).
        """
        policy.require("corebase.modules.consent.grant")
        rec = await self._require(tenant_id, name)
        declared = {p["key"] for p in rec.manifest.get("permissions", [])}
        undeclared = sorted(set(permissions) - declared)
        if undeclared:
            raise LifecycleError(f"permissions not declared by module: {undeclared}")
        merged = sorted(set(rec.consented_permissions) | set(permissions))
        await self._session.execute(
            text("UPDATE modules SET consented_permissions = CAST(:c AS jsonb) WHERE id = :id"),
            {"c": _dump_json(merged), "id": str(rec.id)},
        )
        rec.consented_permissions = merged
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor["type"],
            actor_id=actor["id"],
            action="corebase.audit.permission_consent_granted",
            resource_type="module",
            resource_id=rec.name,
            context={"permissions": permissions},
        )
        return merged

    async def revoke_consent(
        self,
        tenant_id: UUID,
        name: str,
        permissions: list[str],
        *,
        policy: PolicyService,
        audit: AuditService,
        actor: dict[str, str],
    ) -> list[str]:
        policy.require("corebase.modules.consent.grant")
        rec = await self._require(tenant_id, name)
        remaining = sorted(set(rec.consented_permissions) - set(permissions))
        await self._session.execute(
            text("UPDATE modules SET consented_permissions = CAST(:c AS jsonb) WHERE id = :id"),
            {"c": _dump_json(remaining), "id": str(rec.id)},
        )
        rec.consented_permissions = remaining
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor["type"],
            actor_id=actor["id"],
            action="corebase.audit.permission_revoked",
            resource_type="module",
            resource_id=rec.name,
            context={"permissions": permissions},
        )
        return remaining

    async def _require(self, tenant_id: UUID, name: str) -> ModuleRecord:
        rec = await self.get(tenant_id, name)
        if rec is None:
            raise LifecycleError(f"module {name} not registered for tenant")
        return rec


def _dump_json(data: Any) -> str:
    import json

    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def validate_manifest_or_raise(raw: dict[str, Any]) -> dict[str, Any]:
    """Public helper: validate a raw manifest, raising LifecycleError on failure."""
    try:
        return _validate_manifest(raw)
    except ValidationError as exc:  # pragma: no cover - defensive
        raise LifecycleError(str(exc)) from exc


__all__ = [
    "ALLOWED_TRANSITIONS",
    "AVAILABLE",
    "DISABLED",
    "ENABLED",
    "INSTALLED",
    "REGISTERED",
    "LifecycleError",
    "ModuleRecord",
    "ModuleRegistry",
    "validate_manifest_or_raise",
]
