"""User management & RBAC administration routes (§13, INV-15).

All authorization through PolicyService (UI visibility is NOT authorization);
all writes audited; all reads/writes run inside the actor's tenant context
(RLS-scoped). Roles are tenant-scoped; role assignment is explicit (INV-13:
nothing auto-grants — assignment is itself an audited, permission-checked act).
"""

import secrets
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text

from ...account_recovery import request_recovery
from ...audit import AuditService
from ...bootstrap import TENANT_ADMIN_PERMISSIONS
from ...db import is_unique_violation, tenant_session
from ...identity import hash_password
from ...policy import PolicyService
from ...settings import get_settings
from ..language import recovery_delivery
from ..pagination import Page
from ..security import SecurityContext, get_security_context, require_permission

router = APIRouter(prefix="/users", tags=["users"])

#: Creating/promoting a tenant_admin assigns a role carrying powerful platform
#: permissions (roles.manage, consent.grant, audit.read, …) — it is therefore
#: a ROLE-MANAGEMENT act, not merely a user-management act (INV-13: nothing
#: auto-grants). Holding ``corebase.users.manage`` alone can never mint an
#: administrator; the escalation invariant requires ``corebase.roles.manage``
#: — the SAME authority explicit role assignment demands.
GRANT_ADMIN_PERMISSION = "corebase.roles.manage"


class UserOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    email: str
    display_name: str
    disabled: bool


class UserCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    display_name: str = Field(min_length=1, max_length=200)
    password: SecretStr = Field(min_length=8, max_length=200)
    #: Optional: assign tenant_admin at creation (explicit, audited).
    tenant_admin: bool = False


class UserInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=200)


class RoleOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    description: str | None
    is_system: bool


class RoleAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    role_id: UUID


class RoleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    permissions: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        min_length=1, max_length=200
    )


class RoleDetailOut(RoleOut):
    permissions: list[str]


def grantable_permissions(policy: PolicyService) -> list[str]:
    candidates = set(TENANT_ADMIN_PERMISSIONS)
    candidates.update(key for keys in policy.module_permissions.values() for key in keys)
    candidates.update(key for key in policy.permissions if "*" not in key)
    return sorted(key for key in candidates if policy.check(key).allowed)


@router.get("", response_model=list[UserOut])
async def list_users(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.users.read"))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    disabled: bool | None = None,
) -> list[UserOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, email, display_name, disabled_at FROM users"
                    " WHERE (strpos(lower(display_name), lower(:q)) > 0"
                    " OR strpos(lower(email), lower(:q)) > 0)"
                    " AND (CAST(:disabled AS boolean) IS NULL"
                    " OR (disabled_at IS NOT NULL) = :disabled)"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": page.limit, "offset": page.offset, "q": q, "disabled": disabled},
            )
        ).all()
    return [
        UserOut(
            id=str(r[0]),
            email=str(r[1]),
            display_name=str(r[2]),
            disabled=r[3] is not None,
        )
        for r in rows
    ]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreateRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.users.manage"))],
) -> UserOut:
    if body.tenant_admin:
        # INVARIANT (privilege escalation): minting a tenant_admin grants a
        # role with roles.manage/consent.grant/audit.read. That authority may
        # only be conferred by role-management authority — identical to the
        # explicit assignment path. PolicyService is deny-by-default; this is
        # enforced here server-side (UI hiding is not authorization).
        try:
            policy.require(GRANT_ADMIN_PERMISSION)
        except PermissionError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    del policy  # authorization fully enforced above
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        exists = (
            await session.execute(
                text("SELECT 1 FROM users WHERE email = :email"),
                {"email": body.email},
            )
        ).first()
        if exists:
            raise HTTPException(status.HTTP_409_CONFLICT, "email already in use")

        user_id = uuid4()
        try:
            await session.execute(
                text(
                    "INSERT INTO users (id, tenant_id, email, display_name, password_hash)"
                    " VALUES (:id, :tid, :email, :name, :hash)"
                ),
                {
                    "id": str(user_id),
                    "tid": str(ctx.tenant_id),
                    "email": body.email,
                    "name": body.display_name,
                    "hash": hash_password(body.password.get_secret_value()),
                },
            )
        except Exception as exc:
            if is_unique_violation(exc):
                # Duplicate-submission race lost uq_users_tenant_email (H-06):
                # the pre-check above passed, another transaction committed
                # first. This is a conflict with current state, not a 500.
                raise HTTPException(status.HTTP_409_CONFLICT, "email already in use") from exc
            raise
        if body.tenant_admin:
            role_row = (
                await session.execute(
                    text("SELECT id FROM roles WHERE tenant_id = :tid AND name = 'tenant_admin'"),
                    {"tid": str(ctx.tenant_id)},
                )
            ).first()
            if role_row is None:
                raise HTTPException(status.HTTP_409_CONFLICT, "tenant_admin role missing")
            await session.execute(
                text(
                    "INSERT INTO user_roles (id, tenant_id, user_id, role_id)"
                    " VALUES (gen_random_uuid(), :tid, :uid, :rid)"
                ),
                {"tid": str(ctx.tenant_id), "uid": str(user_id), "rid": str(role_row[0])},
            )
            await AuditService(session).record(
                tenant_id=ctx.tenant_id,
                actor_type="user",
                actor_id=str(ctx.user_id),
                action="corebase.audit.permission_granted",
                resource_type="user_role",
                resource_id=str(user_id),
                context={"role": "tenant_admin"},
            )
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.users.created",
            resource_type="user",
            resource_id=str(user_id),
            context={"email": body.email},
        )
    return UserOut(
        id=str(user_id),
        email=body.email,
        display_name=body.display_name,
        disabled=False,
    )


@router.post("/{user_id}/disable", status_code=status.HTTP_204_NO_CONTENT)
async def disable_user(
    user_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.users.manage"))],
) -> None:
    if user_id == ctx.user_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot disable your own account")
    del policy  # authorization enforced by the dependency above
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        result = await session.execute(
            text("UPDATE users SET disabled_at = NOW() WHERE id = :uid AND disabled_at IS NULL"),
            {"uid": str(user_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found or already disabled")
        await session.execute(
            text(
                "UPDATE sessions SET revoked_at = NOW() WHERE user_id = :uid AND revoked_at IS NULL"
            ),
            {"uid": str(user_id)},
        )
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.users.disabled",
            resource_type="user",
            resource_id=str(user_id),
        )


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.roles.read"))],
    page: Annotated[Page, Depends(Page)],
) -> list[RoleOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, name, description, is_system FROM roles"
                    " ORDER BY name ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": page.limit, "offset": page.offset},
            )
        ).all()
    return [
        RoleOut(id=str(r[0]), name=str(r[1]), description=r[2], is_system=bool(r[3])) for r in rows
    ]


@router.post("/roles/assign", status_code=status.HTTP_204_NO_CONTENT)
async def assign_role(
    body: RoleAssignRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.roles.manage"))],
) -> None:
    del policy  # authorization enforced by the dependency above
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        role = (
            await session.execute(
                text("SELECT id FROM roles WHERE id = :rid"),
                {"rid": str(body.role_id)},
            )
        ).first()
        if role is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "role not found")
        user = (
            await session.execute(
                text("SELECT id FROM users WHERE id = :uid"),
                {"uid": str(body.user_id)},
            )
        ).first()
        if user is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found")
        dup = (
            await session.execute(
                text("SELECT 1 FROM user_roles WHERE user_id = :uid AND role_id = :rid"),
                {"uid": str(body.user_id), "rid": str(body.role_id)},
            )
        ).first()
        if dup:
            raise HTTPException(status.HTTP_409_CONFLICT, "role already assigned")
        try:
            await session.execute(
                text(
                    "INSERT INTO user_roles (id, tenant_id, user_id, role_id)"
                    " VALUES (gen_random_uuid(), :tid, :uid, :rid)"
                ),
                {"tid": str(ctx.tenant_id), "uid": str(body.user_id), "rid": str(body.role_id)},
            )
        except Exception as exc:
            if is_unique_violation(exc):
                # Duplicate-assignment race lost uq_user_roles (H-06): the
                # pre-check passed, a concurrent transaction committed first.
                raise HTTPException(status.HTTP_409_CONFLICT, "role already assigned") from exc
            raise
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.audit.permission_granted",
            resource_type="user_role",
            resource_id=str(body.user_id),
            context={"role_id": str(body.role_id)},
        )


@router.post("/{user_id}/enable", status_code=status.HTTP_204_NO_CONTENT)
async def enable_user(
    user_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.users.manage"))],
) -> None:
    del policy
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        result = await session.execute(
            text("UPDATE users SET disabled_at = NULL WHERE id = :uid AND disabled_at IS NOT NULL"),
            {"uid": str(user_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found or already active")
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.users.enabled",
            resource_type="user",
            resource_id=str(user_id),
        )


async def queue_invitation(
    user_id: str, ctx: SecurityContext, request: Request, background: BackgroundTasks
) -> None:
    delivery = recovery_delivery(request)
    if delivery is None:
        raise HTTPException(503, "Configure SMTP before sending invitations")
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT u.email, t.slug FROM users u JOIN tenants t ON t.id = u.tenant_id"
                    " WHERE u.id = :uid AND u.disabled_at IS NULL AND t.disabled_at IS NULL"
                ),
                {"uid": user_id},
            )
        ).first()
        if row is None:
            raise HTTPException(404, "active user not found")
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.users.invitation_requested",
            resource_type="user",
            resource_id=user_id,
        )
    background.add_task(request_recovery, get_settings(), str(row[1]), str(row[0]), delivery)


@router.post("/invite", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def invite_user(
    body: UserInviteRequest,
    request: Request,
    background: BackgroundTasks,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.users.manage"))],
) -> UserOut:
    if recovery_delivery(request) is None:
        raise HTTPException(503, "Configure SMTP before sending invitations")
    user = await create_user(
        UserCreateRequest(
            email=body.email,
            display_name=body.display_name,
            password=SecretStr(secrets.token_urlsafe(32)),
        ),
        ctx,
        policy,
    )
    await queue_invitation(user.id, ctx, request, background)
    return user


@router.post("/{user_id}/invite", status_code=status.HTTP_202_ACCEPTED)
async def resend_invitation(
    user_id: UUID,
    request: Request,
    background: BackgroundTasks,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.users.manage"))],
) -> dict[str, str]:
    del policy
    await queue_invitation(str(user_id), ctx, request, background)
    return {"message": "Invitation requested; email delivery uses the account recovery service."}


@router.get("/permissions", response_model=list[str])
async def permission_catalog(
    policy: Annotated[PolicyService, Depends(require_permission("corebase.roles.manage"))],
) -> list[str]:
    return grantable_permissions(policy)


@router.post("/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
async def create_role(
    body: RoleCreateRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.roles.manage"))],
) -> RoleOut:
    name = body.name.strip()
    if not name or len(set(body.permissions)) != len(body.permissions):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Provide a role name and unique permissions"
        )
    if not set(body.permissions).issubset(grantable_permissions(policy)):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You can grant only permissions currently available to your account",
        )
    role_id = uuid4()
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        try:
            await session.execute(
                text(
                    "INSERT INTO roles (id, tenant_id, name, description, is_system)"
                    " VALUES (:id, :tid, :name, :description, false)"
                ),
                {
                    "id": str(role_id),
                    "tid": str(ctx.tenant_id),
                    "name": name,
                    "description": body.description,
                },
            )
        except Exception as exc:
            if is_unique_violation(exc):
                raise HTTPException(status.HTTP_409_CONFLICT, "role name already in use") from exc
            raise
        for permission in body.permissions:
            await session.execute(
                text(
                    "INSERT INTO role_permissions (id, tenant_id, role_id, permission)"
                    " VALUES (gen_random_uuid(), :tid, :rid, :permission)"
                ),
                {"tid": str(ctx.tenant_id), "rid": str(role_id), "permission": permission},
            )
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.roles.created",
            resource_type="role",
            resource_id=str(role_id),
            context={"name": name, "permissions": body.permissions},
        )
    return RoleOut(id=str(role_id), name=name, description=body.description, is_system=False)


@router.get("/{user_id}/roles", response_model=list[RoleOut])
async def user_roles(
    user_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.roles.read"))],
) -> list[RoleOut]:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        exists = (
            await session.execute(
                text("SELECT 1 FROM users WHERE id = :uid"), {"uid": str(user_id)}
            )
        ).first()
        if exists is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found")
        rows = (
            await session.execute(
                text(
                    "SELECT r.id, r.name, r.description, r.is_system FROM roles r"
                    " JOIN user_roles ur ON ur.role_id = r.id"
                    " WHERE ur.user_id = :uid ORDER BY r.name, r.id"
                ),
                {"uid": str(user_id)},
            )
        ).all()
    return [
        RoleOut(id=str(r[0]), name=str(r[1]), description=r[2], is_system=bool(r[3])) for r in rows
    ]


@router.get("/roles/{role_id}/permissions", response_model=RoleDetailOut)
async def role_details(
    role_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.roles.read"))],
) -> RoleDetailOut:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        row = (
            await session.execute(
                text("SELECT id, name, description, is_system FROM roles WHERE id = :rid"),
                {"rid": str(role_id)},
            )
        ).first()
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "role not found")
        keys = (
            (
                await session.execute(
                    text(
                        "SELECT permission FROM role_permissions WHERE role_id = :rid"
                        " ORDER BY permission"
                    ),
                    {"rid": str(role_id)},
                )
            )
            .scalars()
            .all()
        )
    return RoleDetailOut(
        id=str(row[0]),
        name=str(row[1]),
        description=row[2],
        is_system=bool(row[3]),
        permissions=[str(key) for key in keys],
    )


@router.post("/roles/revoke", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_role(
    body: RoleAssignRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission("corebase.roles.manage"))],
) -> None:
    del policy
    if body.user_id == ctx.user_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ask another administrator to change your own roles"
        )
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        result = await session.execute(
            text("DELETE FROM user_roles WHERE user_id = :uid AND role_id = :rid"),
            {"uid": str(body.user_id), "rid": str(body.role_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise HTTPException(status.HTTP_404_NOT_FOUND, "role assignment not found")
        await AuditService(session).record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.audit.permission_revoked",
            resource_type="user_role",
            resource_id=str(body.user_id),
            context={"role_id": str(body.role_id)},
        )
