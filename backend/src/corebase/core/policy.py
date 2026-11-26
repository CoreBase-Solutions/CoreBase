"""Single authorization choke point (PolicyService) — deny by default."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.errors import ForbiddenError
from corebase.core.models import Branch, RoleAssignment, RolePermission, TenantModule


@dataclass(frozen=True, slots=True)
class Actor:
    tenant_id: UUID
    user_id: UUID
    email: str
    display_name: str
    session_id: UUID | None = None
    csrf_token: str | None = None


class PolicyService:
    """Evaluates RBAC scope and tenant module activation/consent."""

    @staticmethod
    async def _module_permission_allowed(
        session: AsyncSession,
        *,
        tenant_id: UUID,
        permission: str,
    ) -> bool:
        module_key = permission.split(".", 1)[0]
        if module_key == "core":
            return True
        mod = await session.get(TenantModule, (tenant_id, module_key))
        if mod is None or not mod.is_enabled:
            return False
        return permission in mod.consented_permissions

    @classmethod
    async def can(
        cls,
        session: AsyncSession,
        actor: Actor,
        permission: str,
        *,
        company_id: UUID | None = None,
        branch_id: UUID | None = None,
    ) -> bool:
        if not await cls._module_permission_allowed(
            session, tenant_id=actor.tenant_id, permission=permission
        ):
            return False

        stmt = (
            select(RoleAssignment.scope_type, RoleAssignment.scope_id)
            .join(
                RolePermission,
                (RolePermission.tenant_id == RoleAssignment.tenant_id)
                & (RolePermission.role_id == RoleAssignment.role_id),
            )
            .where(
                RoleAssignment.tenant_id == actor.tenant_id,
                RoleAssignment.user_id == actor.user_id,
                RolePermission.permission_key == permission,
            )
        )
        rows = (await session.execute(stmt)).all()
        if not rows:
            return False

        resolved_company_id = company_id
        if resolved_company_id is None and branch_id is not None:
            branch = await session.get(Branch, branch_id)
            if branch is not None and branch.tenant_id == actor.tenant_id:
                resolved_company_id = branch.company_id

        for scope_type, scope_id in rows:
            if scope_type == "tenant":
                return True
            if (
                scope_type == "company"
                and resolved_company_id is not None
                and scope_id == resolved_company_id
            ):
                return True
            if scope_type == "branch" and branch_id is not None and scope_id == branch_id:
                return True

        return False

    @classmethod
    async def require(
        cls,
        session: AsyncSession,
        actor: Actor,
        permission: str,
        *,
        company_id: UUID | None = None,
        branch_id: UUID | None = None,
    ) -> None:
        allowed = await cls.can(
            session,
            actor,
            permission,
            company_id=company_id,
            branch_id=branch_id,
        )
        if not allowed:
            raise ForbiddenError(f"Permission denied: {permission}")

    @classmethod
    async def list_effective_permissions(
        cls,
        session: AsyncSession,
        actor: Actor,
    ) -> list[str]:
        stmt = (
            select(RolePermission.permission_key)
            .distinct()
            .join(
                RoleAssignment,
                (RoleAssignment.tenant_id == RolePermission.tenant_id)
                & (RoleAssignment.role_id == RolePermission.role_id),
            )
            .where(
                RoleAssignment.tenant_id == actor.tenant_id,
                RoleAssignment.user_id == actor.user_id,
            )
        )
        raw_keys = list((await session.scalars(stmt)).all())
        if not raw_keys:
            return []

        mod_rows = (
            await session.scalars(
                select(TenantModule).where(TenantModule.tenant_id == actor.tenant_id)
            )
        ).all()
        enabled_modules = {
            m.module_key: set(m.consented_permissions) for m in mod_rows if m.is_enabled
        }

        effective: list[str] = []
        for key in raw_keys:
            module_key = key.split(".", 1)[0]
            if module_key == "core" or key in enabled_modules.get(module_key, set()):
                effective.append(key)
        return sorted(effective)
