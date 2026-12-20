"""Users, Roles, and Scoped Role Assignments service."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import ColumnElement, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from corebase.core.licensing import current_license
from corebase.core.models import (
    AuditLog,
    Branch,
    Company,
    Permission,
    Role,
    RoleAssignment,
    RolePermission,
    Session,
    User,
)
from corebase.core.policy import Actor, PolicyService
from corebase.core.security import hash_password_async, verify_password_async

MAX_PAGE_LIMIT = 100


async def _lock_tenant_seat_cap(session: AsyncSession, tenant_id: UUID) -> None:
    """Serialize concurrent user creations/reactivations per tenant for exact seat caps."""
    lock_key = int.from_bytes(tenant_id.bytes[:8], "big", signed=True)
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})


async def _count_active_tenant_admins(
    session: AsyncSession,
    *,
    exclude_assignment_id: UUID | None = None,
    exclude_user_id: UUID | None = None,
) -> int:
    stmt = (
        select(func.count(func.distinct(RoleAssignment.user_id)))
        .join(
            Role,
            (Role.tenant_id == RoleAssignment.tenant_id) & (Role.id == RoleAssignment.role_id),
        )
        .join(
            User,
            (User.tenant_id == RoleAssignment.tenant_id) & (User.id == RoleAssignment.user_id),
        )
        .where(
            Role.name == "Tenant Admin",
            RoleAssignment.scope_type == "tenant",
            User.is_active.is_(True),
        )
    )
    if exclude_assignment_id is not None:
        stmt = stmt.where(RoleAssignment.id != exclude_assignment_id)
    if exclude_user_id is not None:
        stmt = stmt.where(RoleAssignment.user_id != exclude_user_id)
    return int((await session.scalar(stmt)) or 0)


async def list_users(
    session: AsyncSession,
    actor: Actor,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[User], int]:
    await PolicyService.require(session, actor, "core.user.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    total = int((await session.scalar(select(func.count(User.id)))) or 0)
    rows = list(
        (
            await session.scalars(
                select(User)
                .order_by(User.display_name.asc(), User.id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_user(
    session: AsyncSession,
    actor: Actor,
    *,
    email: str,
    display_name: str,
    password: str,
) -> User:
    await PolicyService.require(session, actor, "core.user.write")
    lic = current_license()
    if lic.max_users > 0:
        await _lock_tenant_seat_cap(session, actor.tenant_id)
        active_count = int(
            (await session.scalar(select(func.count(User.id)).where(User.is_active.is_(True)))) or 0
        )
        if active_count >= lic.max_users:
            raise ConflictError(
                f"License seat limit reached ({active_count}/{lic.max_users} active users)."
            )
    try:
        pw_hash = await hash_password_async(password)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    user = User(
        tenant_id=actor.tenant_id,
        email=email.strip().lower(),
        display_name=display_name.strip(),
        password_hash=pw_hash,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"A user with email '{user.email}' already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.user.created",
        resource_type="user",
        resource_id=user.id,
        payload={"email": user.email, "display_name": user.display_name},
    )
    await session.commit()
    return user


async def set_user_active(
    session: AsyncSession,
    actor: Actor,
    *,
    user_id: UUID,
    is_active: bool,
) -> User:
    await PolicyService.require(session, actor, "core.user.write")
    if user_id == actor.user_id and not is_active:
        raise ConflictError("You cannot deactivate your own account.")

    user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise NotFoundError("User not found.")

    if is_active and not user.is_active:
        lic = current_license()
        if lic.max_users > 0:
            await _lock_tenant_seat_cap(session, actor.tenant_id)
            active_count = int(
                (await session.scalar(select(func.count(User.id)).where(User.is_active.is_(True))))
                or 0
            )
            if active_count >= lic.max_users:
                raise ConflictError(
                    f"License seat limit reached ({active_count}/{lic.max_users} active users)."
                )
    elif not is_active and user.is_active:
        remaining_admins = await _count_active_tenant_admins(session, exclude_user_id=user.id)
        if remaining_admins == 0:
            raise ConflictError("Cannot deactivate the last active Tenant Admin.")

    user.is_active = is_active
    if not is_active:
        await session.execute(
            update(Session)
            .where(Session.user_id == user_id, Session.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.user.status_changed",
        resource_type="user",
        resource_id=user.id,
        payload={"is_active": is_active},
    )
    await session.commit()
    return user


async def change_own_password(
    session: AsyncSession,
    actor: Actor,
    *,
    current_password: str,
    new_password: str,
) -> None:
    user = await session.scalar(select(User).where(User.id == actor.user_id).with_for_update())
    if user is None or not await verify_password_async(current_password, user.password_hash):
        raise UnauthorizedError("Current password is incorrect.")
    try:
        user.password_hash = await hash_password_async(new_password)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    # Revoke all other active sessions for this user
    revoke_stmt = update(Session).where(
        Session.user_id == actor.user_id,
        Session.revoked_at.is_(None),
    )
    if actor.session_id is not None:
        revoke_stmt = revoke_stmt.where(Session.id != actor.session_id)
    await session.execute(revoke_stmt.values(revoked_at=datetime.now(UTC)))

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.auth.password_changed",
        resource_type="user",
        resource_id=actor.user_id,
    )
    await session.commit()


async def admin_reset_password(
    session: AsyncSession,
    actor: Actor,
    *,
    user_id: UUID,
    new_password: str,
) -> None:
    """Admin-initiated password reset that also revokes all active sessions of the target user."""
    await PolicyService.require(session, actor, "core.user.write")
    user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise NotFoundError("User not found.")

    # P0-SEC-1: Caller may only reset passwords of users whose permissions they dominate
    if user.id != actor.user_id:
        target_perms = set(
            await PolicyService.list_user_effective_permissions(
                session, tenant_id=actor.tenant_id, user_id=user.id
            )
        )
        caller_tenant_perms = await PolicyService.list_tenant_scoped_permissions(session, actor)
        excess = sorted(target_perms - caller_tenant_perms)
        if excess:
            raise ForbiddenError(
                "Cannot reset password for a user with higher or broader privileges."
            )

    try:
        user.password_hash = await hash_password_async(new_password)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    await session.execute(
        update(Session)
        .where(Session.user_id == user_id, Session.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.user.password_reset",
        resource_type="user",
        resource_id=user.id,
        payload={"target_email": user.email},
    )
    await session.commit()


async def list_audit_logs(
    session: AsyncSession,
    actor: Actor,
    *,
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    actor_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    """Read-only paginated access to the tenant's append-only audit log."""
    await PolicyService.require(session, actor, "core.audit.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if action and action.strip():
        escaped = action.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(AuditLog.action.ilike(f"%{escaped}%", escape="\\"))
    if resource_type and resource_type.strip():
        filters.append(AuditLog.resource_type == resource_type.strip())
    if resource_id and resource_id.strip():
        filters.append(AuditLog.resource_id == resource_id.strip())
    if actor_id is not None:
        filters.append(AuditLog.actor_id == actor_id)

    total = int((await session.scalar(select(func.count(AuditLog.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(AuditLog)
                .where(*filters)
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def list_permissions(session: AsyncSession, actor: Actor) -> list[Permission]:
    await PolicyService.require(session, actor, "core.user.read")
    return list((await session.scalars(select(Permission).order_by(Permission.key.asc()))).all())


async def list_roles(
    session: AsyncSession,
    actor: Actor,
) -> list[tuple[Role, list[str]]]:
    await PolicyService.require(session, actor, "core.user.read")
    roles = list((await session.scalars(select(Role).order_by(Role.name.asc()))).all())
    if not roles:
        return []
    rp_rows = (await session.scalars(select(RolePermission))).all()
    by_role: dict[UUID, list[str]] = {}
    for rp in rp_rows:
        by_role.setdefault(rp.role_id, []).append(rp.permission_key)
    return [(r, sorted(by_role.get(r.id, []))) for r in roles]


async def create_role(
    session: AsyncSession,
    actor: Actor,
    *,
    name: str,
    description: str,
    permissions: list[str],
) -> tuple[Role, list[str]]:
    await PolicyService.require(session, actor, "core.user.write")
    valid_keys = set((await session.scalars(select(Permission.key))).all())
    requested = sorted(set(permissions))
    unknown = [k for k in requested if k not in valid_keys]
    if unknown:
        raise ValidationError(f"Unknown permission keys: {', '.join(unknown)}")

    # P0-SEC-1: Scope-aware privilege escalation guard — creating a reusable role requires
    # holding all requested permissions at tenant-wide scope so scoped perms cannot escalate.
    caller_tenant_perms = await PolicyService.list_tenant_scoped_permissions(session, actor)
    disallowed = [k for k in requested if k not in caller_tenant_perms]
    if disallowed:
        raise ForbiddenError(
            f"Cannot grant permissions you do not hold at tenant scope: {', '.join(disallowed)}"
        )

    role = Role(
        tenant_id=actor.tenant_id,
        name=name.strip(),
        description=description.strip(),
        is_system=False,
    )
    session.add(role)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Role '{role.name}' already exists.") from exc

    for key in requested:
        session.add(
            RolePermission(
                tenant_id=actor.tenant_id,
                role_id=role.id,
                permission_key=key,
            )
        )

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.role.created",
        resource_type="role",
        resource_id=role.id,
        payload={"name": role.name, "permissions": requested},
    )
    await session.commit()
    return role, requested


async def list_role_assignments(
    session: AsyncSession,
    actor: Actor,
    *,
    user_id: UUID | None = None,
) -> list[RoleAssignment]:
    await PolicyService.require(session, actor, "core.user.read")
    stmt = select(RoleAssignment)
    if user_id is not None:
        stmt = stmt.where(RoleAssignment.user_id == user_id)
    return list((await session.scalars(stmt.order_by(RoleAssignment.created_at.desc()))).all())


async def assign_role(
    session: AsyncSession,
    actor: Actor,
    *,
    user_id: UUID,
    role_id: UUID,
    scope_type: str,
    scope_id: UUID | None,
) -> RoleAssignment:
    await PolicyService.require(session, actor, "core.user.write")
    if await session.get(User, user_id) is None:
        raise NotFoundError("User not found.")
    if await session.get(Role, role_id) is None:
        raise NotFoundError("Role not found.")

    if scope_type == "tenant":
        if scope_id is not None:
            raise ValidationError("Tenant-scoped assignment must not set scope_id.")
    elif scope_type == "company":
        if scope_id is None or await session.get(Company, scope_id) is None:
            raise NotFoundError("Target company not found.")
    elif scope_type == "branch":
        if scope_id is None or await session.get(Branch, scope_id) is None:
            raise NotFoundError("Target branch not found.")
    else:
        raise ValidationError("Invalid scope_type.")

    # P0-SEC-1: Caller must hold EVERY permission in the role at the target scope
    role_perms = list(
        (
            await session.scalars(
                select(RolePermission.permission_key).where(RolePermission.role_id == role_id)
            )
        ).all()
    )
    missing = await PolicyService.can_all_at_scope(
        session, actor, role_perms, scope_type=scope_type, scope_id=scope_id
    )
    if missing:
        raise ForbiddenError(
            f"Cannot assign role with permissions you do not hold at {scope_type} scope: "
            f"{', '.join(missing)}"
        )

    existing = await session.scalar(
        select(RoleAssignment).where(
            RoleAssignment.user_id == user_id,
            RoleAssignment.role_id == role_id,
            RoleAssignment.scope_type == scope_type,
            RoleAssignment.scope_id == scope_id,
        )
    )
    if existing is not None:
        return existing

    assignment = RoleAssignment(
        tenant_id=actor.tenant_id,
        user_id=user_id,
        role_id=role_id,
        scope_type=scope_type,
        scope_id=scope_id,
    )
    session.add(assignment)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.role.assigned",
        resource_type="role_assignment",
        resource_id=assignment.id,
        payload={
            "user_id": str(user_id),
            "role_id": str(role_id),
            "scope_type": scope_type,
            "scope_id": str(scope_id) if scope_id else None,
        },
    )
    await session.commit()
    return assignment


async def revoke_role_assignment(
    session: AsyncSession,
    actor: Actor,
    *,
    assignment_id: UUID,
) -> None:
    await PolicyService.require(session, actor, "core.user.write")
    assignment = await session.get(RoleAssignment, assignment_id)
    if assignment is None:
        raise NotFoundError("Role assignment not found.")

    role = await session.get(Role, assignment.role_id)
    if role is not None and role.name == "Tenant Admin" and assignment.scope_type == "tenant":
        remaining = await _count_active_tenant_admins(session, exclude_assignment_id=assignment.id)
        if remaining == 0:
            raise ConflictError("Cannot revoke the last active Tenant Admin role assignment.")

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.role.revoked",
        resource_type="role_assignment",
        resource_id=assignment.id,
        payload={"user_id": str(assignment.user_id), "role_id": str(assignment.role_id)},
    )
    await session.delete(assignment)
    await session.commit()
