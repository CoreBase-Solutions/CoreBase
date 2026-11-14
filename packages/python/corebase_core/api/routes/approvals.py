"""Approvals routes — Exit Gate 3 API surface (ADR-0012, §57).

The approvals primitive exposed through the API: request/decide/cancel/list.
Creating a request requires explicit authority (``corebase.approvals.request``)
and validates the requested permission identifier + payload bounds (provenance
safety — a future executor may treat an approved request as authority).
Decision authorization flows through PolicyService (the decision requires the
permission the request itself demands — enforced inside
``ApprovalsService.decide``); separation of duties is enforced (requester
cannot decide); every decision is audited; terminal transitions are
concurrency-safe (conditional UPDATE).

Error semantics: authorization denials map to 403, lifecycle/state conflicts
(map to 409 — never conflated.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text

from ...approvals import (
    MAX_PAYLOAD_BYTES,
    MAX_PERMISSION_LENGTH,
    ApprovalError,
    ApprovalsService,
    validate_requested_permission,
)
from ...audit import AuditService
from ...db import tenant_session
from ...policy import PolicyService
from ...settings import get_settings
from ..pagination import Page
from ..security import SecurityContext, get_security_context, require_permission

router = APIRouter(prefix="/approvals", tags=["approvals"])

#: Authority required to CREATE an approval request. Keeping request-creation
#: behind an explicit permission prevents any arbitrary tenant member from
#: planting requests that name privileged permissions (provenance safety).
REQUEST_PERMISSION = "corebase.approvals.request"


class ApprovalOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    subject_type: str
    subject_id: str
    requested_by: str
    permission: str
    payload: dict[str, Any]
    status: str
    decided_by: str | None
    decided_at: str | None
    decision_note: str | None
    created_at: str


class ApprovalCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_type: str = Field(min_length=1, max_length=100)
    subject_id: str = Field(min_length=1, max_length=200)
    permission: str = Field(min_length=1, max_length=MAX_PERMISSION_LENGTH)
    payload: dict[str, Any] = {}

    @field_validator("permission")
    @classmethod
    def _permission_is_concrete(cls, value: str) -> str:
        # API-edge mirror of the service invariant: only concrete, well-formed
        # permission identifiers may be requested (never wildcards).
        try:
            validate_requested_permission(value)
        except ApprovalError as exc:
            raise ValueError(str(exc)) from exc
        return value

    @field_validator("payload")
    @classmethod
    def _payload_is_bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        import json

        if len(json.dumps(value, default=str)) > MAX_PAYLOAD_BYTES:
            raise ValueError("payload too large")
        return value


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool
    note: str | None = Field(default=None, max_length=1000)


def _out(row: Any) -> ApprovalOut:
    return ApprovalOut(
        id=str(row[0]),
        subject_type=str(row[1]),
        subject_id=str(row[2]),
        requested_by=str(row[3]),
        permission=str(row[4]),
        payload=row[5] if isinstance(row[5], dict) else {},
        status=str(row[6]),
        decided_by=row[7],
        decided_at=row[8],
        decision_note=row[9],
        created_at=str(row[10]),
    )


_SELECT = (
    "SELECT id, subject_type, subject_id, requested_by, permission, payload,"
    " status, decided_by, decided_at, decision_note, created_at FROM approvals"
)


@router.get("", response_model=list[ApprovalOut])
async def list_approvals(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.approvals.read"))],
    page: Annotated[Page, Depends(Page)],
) -> list[ApprovalOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(f"{_SELECT} ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"),
                {"limit": page.limit, "offset": page.offset},
            )
        ).all()
    return [_out(r) for r in rows]


@router.post("", response_model=ApprovalOut, status_code=status.HTTP_201_CREATED)
async def create_approval(
    body: ApprovalCreateRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(REQUEST_PERMISSION))],
) -> ApprovalOut:
    """Create a pending approval request (explicit request authority required)."""
    del policy  # authorization enforced by the dependency above
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        rec = await ApprovalsService(session, AuditService(session)).request(
            tenant_id=ctx.tenant_id,
            subject_type=body.subject_type,
            subject_id=body.subject_id,
            permission=body.permission,
            payload=body.payload,
            requested_by=str(ctx.user_id),
        )
        row = (
            await session.execute(text(f"{_SELECT} WHERE id = :id"), {"id": str(rec.id)})
        ).first()
    return _out(row)


@router.post("/{request_id}/decision", response_model=ApprovalOut)
async def decide_approval(
    request_id: UUID,
    body: ApprovalDecisionRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> ApprovalOut:
    """Decide a pending request (approve/reject).

    The decision permission is the one the request itself demands — checked
    through PolicyService inside the service; SoD blocks the requester.
    """
    settings = get_settings()

    # Build the caller's PolicyService (role-resolved, RLS-scoped).
    async with tenant_session(settings, ctx.tenant_id, commit=False) as resolve:
        rows = (
            await resolve.execute(
                text(
                    "SELECT rp.permission FROM user_roles ur"
                    " JOIN role_permissions rp ON rp.role_id = ur.role_id"
                    " WHERE ur.user_id = :uid"
                ),
                {"uid": str(ctx.user_id)},
            )
        ).all()
    policy = PolicyService(
        actor=ctx.actor,
        tenant_id=ctx.tenant_id,
        permissions=frozenset(str(r[0]) for r in rows),
    )
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            rec = await ApprovalsService(session, AuditService(session)).decide(
                tenant_id=ctx.tenant_id,
                request_id=request_id,
                approve=body.approve,
                decided_by=str(ctx.user_id),
                policy=policy,
                note=body.note,
            )
    except ApprovalError as exc:
        # State conflict (already decided / not pending / SoD) — NOT an
        # authorization failure; those surface as 403 below.
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except PermissionError as exc:
        # The decider lacks the permission the request demands — an
        # authorization denial maps to 403, never 409 (F-11).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    row = rec
    return ApprovalOut(
        id=str(row.id),
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        requested_by=row.requested_by,
        permission=row.permission,
        payload=row.payload,
        status=row.status,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        decision_note=row.decision_note,
        created_at=row.created_at,
    )


@router.post("/{request_id}/cancel", response_model=ApprovalOut)
async def cancel_approval(
    request_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> ApprovalOut:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id) as session:
            rec = await ApprovalsService(session, AuditService(session)).cancel(
                tenant_id=ctx.tenant_id,
                request_id=request_id,
                cancelled_by=str(ctx.user_id),
            )
    except ApprovalError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return ApprovalOut(
        id=str(rec.id),
        subject_type=rec.subject_type,
        subject_id=rec.subject_id,
        requested_by=rec.requested_by,
        permission=rec.permission,
        payload=rec.payload,
        status=rec.status,
        decided_by=rec.decided_by,
        decided_at=rec.decided_at,
        decision_note=rec.decision_note,
        created_at=rec.created_at,
    )


__all__ = ["router"]
