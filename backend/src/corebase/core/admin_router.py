"""Core admin routes: Users, Roles, Numbering, Approvals, and Tenant Modules."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core import (
    approvals_service,
    attachments_service,
    modules_service,
    numbering,
    users_service,
)
from corebase.core.db import get_db
from corebase.core.licensing import current_license
from corebase.core.models import User
from corebase.core.policy import Actor, PolicyService
from corebase.core.query import read_upload_limited
from corebase.core.router import get_current_actor
from corebase.core.schemas import (
    ApprovalCreate,
    ApprovalDecision,
    ApprovalOut,
    AttachmentOut,
    AuditLogOut,
    LicenseStatusOut,
    NumberSeriesOut,
    NumberSeriesUpsert,
    PaginatedResponse,
    PasswordChangeRequest,
    PasswordResetRequest,
    PermissionOut,
    RoleAssignmentCreate,
    RoleAssignmentOut,
    RoleCreate,
    RoleOut,
    TenantModuleOut,
    TenantModuleUpdate,
    UserCreate,
    UserOut,
    UserStatusUpdate,
)

admin_router = APIRouter(prefix="/api/v1")


@admin_router.post("/auth/password", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
async def auth_change_password(
    body: PasswordChangeRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await users_service.change_own_password(
        session,
        actor,
        current_password=body.current_password,
        new_password=body.new_password,
    )


@admin_router.get("/users", response_model=PaginatedResponse[UserOut], tags=["users"])
async def users_list(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[UserOut]:
    rows, total = await users_service.list_users(session, actor, limit=limit, offset=offset)
    return PaginatedResponse(
        items=[UserOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@admin_router.post(
    "/users",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    tags=["users"],
)
async def users_create(
    body: UserCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> UserOut:
    user = await users_service.create_user(
        session,
        actor,
        email=body.email,
        display_name=body.display_name,
        password=body.password,
    )
    return UserOut.model_validate(user)


@admin_router.patch("/users/{user_id}/status", response_model=UserOut, tags=["users"])
async def users_set_status(
    user_id: UUID,
    body: UserStatusUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> UserOut:
    user = await users_service.set_user_active(
        session, actor, user_id=user_id, is_active=body.is_active
    )
    return UserOut.model_validate(user)


@admin_router.post(
    "/users/{user_id}/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["users"],
)
async def users_reset_password(
    user_id: UUID,
    body: PasswordResetRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await users_service.admin_reset_password(
        session, actor, user_id=user_id, new_password=body.new_password
    )


@admin_router.get("/audit-logs", response_model=PaginatedResponse[AuditLogOut], tags=["audit"])
async def audit_logs_list(
    action: str | None = Query(default=None, max_length=120),
    resource_type: str | None = Query(default=None, max_length=64),
    resource_id: str | None = Query(default=None, max_length=128),
    actor_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AuditLogOut]:
    rows, total = await users_service.list_audit_logs(
        session,
        actor,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        actor_id=actor_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[AuditLogOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@admin_router.get("/permissions", response_model=list[PermissionOut], tags=["roles"])
async def permissions_list(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[PermissionOut]:
    rows = await users_service.list_permissions(session, actor)
    return [PermissionOut.model_validate(r) for r in rows]


@admin_router.get("/roles", response_model=list[RoleOut], tags=["roles"])
async def roles_list(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[RoleOut]:
    pairs = await users_service.list_roles(session, actor)
    return [
        RoleOut(
            id=r.id,
            name=r.name,
            description=r.description,
            is_system=r.is_system,
            permissions=perms,
            created_at=r.created_at,
        )
        for r, perms in pairs
    ]


@admin_router.post(
    "/roles",
    response_model=RoleOut,
    status_code=status.HTTP_201_CREATED,
    tags=["roles"],
)
async def roles_create(
    body: RoleCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> RoleOut:
    role, perms = await users_service.create_role(
        session,
        actor,
        name=body.name,
        description=body.description,
        permissions=body.permissions,
    )
    return RoleOut(
        id=role.id,
        name=role.name,
        description=role.description,
        is_system=role.is_system,
        permissions=perms,
        created_at=role.created_at,
    )


@admin_router.get("/role-assignments", response_model=list[RoleAssignmentOut], tags=["roles"])
async def role_assignments_list(
    user_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[RoleAssignmentOut]:
    rows = await users_service.list_role_assignments(session, actor, user_id=user_id)
    return [RoleAssignmentOut.model_validate(r) for r in rows]


@admin_router.post(
    "/role-assignments",
    response_model=RoleAssignmentOut,
    status_code=status.HTTP_201_CREATED,
    tags=["roles"],
)
async def role_assignments_create(
    body: RoleAssignmentCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> RoleAssignmentOut:
    row = await users_service.assign_role(
        session,
        actor,
        user_id=body.user_id,
        role_id=body.role_id,
        scope_type=body.scope_type,
        scope_id=body.scope_id,
    )
    return RoleAssignmentOut.model_validate(row)


@admin_router.delete(
    "/role-assignments/{assignment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["roles"],
)
async def role_assignments_delete(
    assignment_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await users_service.revoke_role_assignment(session, actor, assignment_id=assignment_id)


@admin_router.get("/number-series", response_model=list[NumberSeriesOut], tags=["companies"])
async def number_series_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[NumberSeriesOut]:
    rows = await numbering.list_number_series(session, actor, company_id=company_id)
    return [NumberSeriesOut.model_validate(r) for r in rows]


@admin_router.put("/number-series", response_model=NumberSeriesOut, tags=["companies"])
async def number_series_upsert(
    body: NumberSeriesUpsert,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> NumberSeriesOut:
    row = await numbering.upsert_number_series(
        session,
        actor,
        company_id=body.company_id,
        doc_type=body.doc_type,
        prefix=body.prefix,
        padding=body.padding,
        is_active=body.is_active,
        reset_yearly=body.reset_yearly,
    )
    return NumberSeriesOut.model_validate(row)


@admin_router.get("/approvals", response_model=PaginatedResponse[ApprovalOut], tags=["approvals"])
async def approvals_list(
    approval_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ApprovalOut]:
    rows, total = await approvals_service.list_approvals(
        session, actor, status=approval_status, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[ApprovalOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@admin_router.post(
    "/approvals",
    response_model=ApprovalOut,
    status_code=status.HTTP_201_CREATED,
    tags=["approvals"],
)
async def approvals_create(
    body: ApprovalCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ApprovalOut:
    row = await approvals_service.request_approval(
        session,
        actor,
        company_id=body.company_id,
        resource_type=body.resource_type,
        resource_id=body.resource_id,
        resource_version=body.resource_version,
        action=body.action,
    )
    return ApprovalOut.model_validate(row)


@admin_router.post(
    "/approvals/{approval_id}/decision",
    response_model=ApprovalOut,
    tags=["approvals"],
)
async def approvals_decide(
    approval_id: UUID,
    body: ApprovalDecision,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ApprovalOut:
    row = await approvals_service.decide_approval(
        session,
        actor,
        approval_id=approval_id,
        decision=body.decision,
        note=body.note,
    )
    return ApprovalOut.model_validate(row)


@admin_router.get("/tenant-modules", response_model=list[TenantModuleOut], tags=["modules"])
async def tenant_modules_list(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[TenantModuleOut]:
    rows = await modules_service.list_tenant_modules(session, actor)
    return [TenantModuleOut.model_validate(r) for r in rows]


@admin_router.put(
    "/tenant-modules/{module_key}",
    response_model=TenantModuleOut,
    tags=["modules"],
)
async def tenant_modules_configure(
    module_key: str,
    body: TenantModuleUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> TenantModuleOut:
    row = await modules_service.configure_tenant_module(
        session,
        actor,
        module_key=module_key,
        is_enabled=body.is_enabled,
        consented_permissions=body.consented_permissions,
    )
    return TenantModuleOut.model_validate(row)


@admin_router.get("/system/license", response_model=LicenseStatusOut, tags=["system"])
async def system_license_status(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> LicenseStatusOut:
    await PolicyService.require(session, actor, "core.module.manage")
    lic = current_license()
    active_users = int(
        (await session.scalar(select(func.count(User.id)).where(User.is_active.is_(True)))) or 0
    )
    return LicenseStatusOut(
        customer_name=lic.customer_name,
        mode=lic.mode,
        is_valid=lic.is_valid,
        licensed_modules=list(lic.licensed_modules),
        max_users=lic.max_users,
        active_users=active_users,
        expires_at=lic.expires_at.isoformat() if lic.expires_at else None,
        reason=lic.reason,
    )


@admin_router.get("/attachments", response_model=list[AttachmentOut], tags=["attachments"])
async def attachments_list(
    resource_type: str = Query(min_length=1, max_length=48),
    resource_id: str = Query(min_length=1, max_length=128),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[AttachmentOut]:
    rows = await attachments_service.list_attachments(
        session,
        actor,
        resource_type=resource_type,
        resource_id=resource_id,
        limit=limit,
        offset=offset,
    )
    return [AttachmentOut.model_validate(r) for r in rows]


@admin_router.post(
    "/attachments",
    response_model=AttachmentOut,
    status_code=status.HTTP_201_CREATED,
    tags=["attachments"],
)
async def attachments_upload(
    resource_type: str = Form(..., min_length=1, max_length=48),
    resource_id: str = Form(..., min_length=1, max_length=128),
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> AttachmentOut:
    content = await read_upload_limited(
        file,
        max_bytes=attachments_service.MAX_ATTACHMENT_BYTES,
        label="Attachment",
    )
    att = await attachments_service.upload_attachment(
        session,
        actor,
        resource_type=resource_type,
        resource_id=resource_id,
        filename=file.filename or "document.bin",
        content_type=file.content_type or "application/octet-stream",
        content=content,
    )
    return AttachmentOut.model_validate(att)


@admin_router.get("/attachments/{attachment_id}/download", tags=["attachments"])
async def attachments_download(
    attachment_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    att, blob_path = await attachments_service.prepare_attachment_stream(
        session, actor, attachment_id
    )
    safe_mime = (
        att.content_type
        if att.content_type in attachments_service.SAFE_ATTACHMENT_CONTENT_TYPES
        else "application/octet-stream"
    )
    return StreamingResponse(
        attachments_service.stream_blob_chunks(blob_path),
        media_type=safe_mime,
        headers={
            "Content-Disposition": f'attachment; filename="{att.filename}"',
            "Content-Length": str(att.size_bytes),
            "X-Content-Type-Options": "nosniff",
        },
    )


@admin_router.delete(
    "/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["attachments"],
)
async def attachments_delete(
    attachment_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await attachments_service.delete_attachment(session, actor, attachment_id)
