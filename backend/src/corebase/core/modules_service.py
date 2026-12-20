"""Per-tenant module activation and explicit permission consent service."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ForbiddenError, ValidationError
from corebase.core.licensing import current_license
from corebase.core.models import Permission, TenantModule
from corebase.core.policy import Actor, PolicyService


async def list_tenant_modules(session: AsyncSession, actor: Actor) -> list[TenantModule]:
    await PolicyService.require(session, actor, "core.module.manage")
    return list(
        (await session.scalars(select(TenantModule).order_by(TenantModule.module_key.asc()))).all()
    )


async def configure_tenant_module(
    session: AsyncSession,
    actor: Actor,
    *,
    module_key: str,
    is_enabled: bool,
    consented_permissions: list[str],
) -> TenantModule:
    await PolicyService.require(session, actor, "core.module.manage")
    key = module_key.strip().lower()
    if not key or key == "core":
        raise ValidationError("Core platform cannot be toggled as an optional module.")

    module_perms = set(
        (await session.scalars(select(Permission.key).where(Permission.module == key))).all()
    )
    if not module_perms:
        raise ValidationError(f"Unknown module '{key}'.")
    lic = current_license()
    if is_enabled and lic.mode == "licensed" and key not in lic.licensed_modules:
        raise ForbiddenError(f"Module '{key}' is not included in the active server license.")
    requested = sorted(set(consented_permissions))
    invalid = [p for p in requested if p not in module_perms]
    if invalid:
        raise ValidationError(f"Permissions do not belong to module '{key}': {', '.join(invalid)}")

    mod = await session.get(TenantModule, (actor.tenant_id, key))
    now = datetime.now(UTC)
    if mod is None:
        mod = TenantModule(
            tenant_id=actor.tenant_id,
            module_key=key,
            is_enabled=is_enabled,
            consented_permissions=requested,
            updated_at=now,
        )
        session.add(mod)
    else:
        mod.is_enabled = is_enabled
        mod.consented_permissions = requested
        mod.updated_at = now

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.module.configured",
        resource_type="tenant_module",
        resource_id=key,
        payload={"is_enabled": is_enabled, "consented_permissions": requested},
    )
    await session.commit()
    return mod
