"""Single authorization choke point (PolicyService) — deny by default."""

from __future__ import annotations

from collections.abc import Iterable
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
    async def allowed_company_ids(
        cls,
        session: AsyncSession,
        actor: Actor,
        permission: str,
        *,
        company_id: UUID | None = None,
    ) -> set[UUID] | None:
        """Resolve which companies ``actor`` may access for ``permission``.

        - If ``company_id`` is supplied, requires access to that specific company and returns
          ``{company_id}``.
        - Otherwise returns ``None`` if the actor has tenant-wide scope for ``permission``,
          or a non-empty ``set[UUID]`` of permitted company IDs (raises ``ForbiddenError`` if
          the actor has no access to any company).
        """
        if company_id is not None:
            await cls.require(session, actor, permission, company_id=company_id)
            return {company_id}

        if not await cls._module_permission_allowed(
            session, tenant_id=actor.tenant_id, permission=permission
        ):
            raise ForbiddenError(f"Permission denied: {permission}")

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
            raise ForbiddenError(f"Permission denied: {permission}")

        company_ids: set[UUID] = set()
        branch_ids: set[UUID] = set()
        for scope_type, scope_id in rows:
            if scope_type == "tenant":
                return None
            if scope_type == "company" and scope_id is not None:
                company_ids.add(scope_id)
            elif scope_type == "branch" and scope_id is not None:
                branch_ids.add(scope_id)

        if branch_ids:
            branch_companies = (
                await session.scalars(select(Branch.company_id).where(Branch.id.in_(branch_ids)))
            ).all()
            company_ids.update(branch_companies)

        if not company_ids:
            raise ForbiddenError(f"Permission denied: {permission}")
        return company_ids

    @classmethod
    async def list_tenant_scoped_permissions(
        cls,
        session: AsyncSession,
        actor: Actor,
    ) -> set[str]:
        """Return permissions held by ``actor`` specifically at tenant-wide scope."""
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
                RoleAssignment.scope_type == "tenant",
            )
        )
        raw_keys = list((await session.scalars(stmt)).all())
        if not raw_keys:
            return set()
        return set(await cls._filter_consented(session, actor.tenant_id, raw_keys))

    @classmethod
    async def can_all_at_scope(
        cls,
        session: AsyncSession,
        actor: Actor,
        permissions: Iterable[str],
        *,
        scope_type: str,
        scope_id: UUID | None,
    ) -> list[str]:
        """Return any permissions in ``permissions`` that ``actor`` lacks at the given scope."""
        missing: list[str] = []
        company_id = scope_id if scope_type == "company" else None
        branch_id = scope_id if scope_type == "branch" else None
        for perm in permissions:
            if not await cls.can(
                session,
                actor,
                perm,
                company_id=company_id,
                branch_id=branch_id,
            ):
                missing.append(perm)
        return sorted(missing)

    @classmethod
    async def _filter_consented(
        cls,
        session: AsyncSession,
        tenant_id: UUID,
        raw_keys: list[str],
    ) -> list[str]:
        mod_rows = (
            await session.scalars(select(TenantModule).where(TenantModule.tenant_id == tenant_id))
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

    @classmethod
    async def list_user_effective_permissions(
        cls,
        session: AsyncSession,
        *,
        tenant_id: UUID,
        user_id: UUID,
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
                RoleAssignment.tenant_id == tenant_id,
                RoleAssignment.user_id == user_id,
            )
        )
        raw_keys = list((await session.scalars(stmt)).all())
        if not raw_keys:
            return []
        return await cls._filter_consented(session, tenant_id, raw_keys)

    @classmethod
    async def list_effective_permissions(
        cls,
        session: AsyncSession,
        actor: Actor,
    ) -> list[str]:
        return await cls.list_user_effective_permissions(
            session, tenant_id=actor.tenant_id, user_id=actor.user_id
        )
