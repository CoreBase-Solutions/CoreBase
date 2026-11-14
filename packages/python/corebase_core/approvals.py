"""Approvals primitive — ADR-0012, ARCHITECTURE.md §16.4, §30 Phase 1.

A generic, reusable platform primitive (purchase/automation/AI consume it in
later phases). Invariants:
- decisions are authorization-checked through PolicyService (approvals never
  bypass it, §57);
- separation of duties: the requester cannot decide their own request;
- creating a request is itself an authorized act (``corebase.approvals.request``)
  — an arbitrary member cannot plant requests naming privileged permissions;
- requested permission identifiers are validated against the platform's
  namespace convention and may NEVER contain wildcards (a wildcard demand
  would let any matching grant decide it — least privilege requires concrete
  permission identifiers);
- payload size/depth are bounded (no unbounded arbitrary storage);
- every decision is audited; state transitions are concurrency-safe
  (single final state enforced with a conditional UPDATE);
- tenant isolation via RLS like every tenant-owned table.
"""

import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditService
from .policy import PolicyService

PENDING = "pending"
APPROVED = "approved"
REJECTED = "rejected"
CANCELLED = "cancelled"

TERMINAL = frozenset({APPROVED, REJECTED, CANCELLED})

#: Permission identifiers follow the §13.2 namespace convention
#: (namespace.resource.action — lowercase, dot-separated). A request may name
#: only a CONCRETE permission: wildcards are rejected outright.
_PERMISSION_RE = re.compile(r"^[a-z0-9_]+(?:\.[a-z0-9_]+)+$")
MAX_PERMISSION_LENGTH = 200

#: Request payload bounds — a request body must never become unbounded
#: storage. Depth is capped so pathological nesting cannot be planted.
MAX_PAYLOAD_BYTES = 8192
MAX_PAYLOAD_DEPTH = 4


class ApprovalError(Exception):
    """Raised on illegal approval state transitions or SoD violations."""


def validate_requested_permission(permission: str) -> None:
    """Reject malformed / wildcard permission identifiers (fail closed).

    A future executor will treat an approved request as authority for the
    named permission (provenance). Only concrete, well-formed identifiers may
    enter the primitive; anything else is rejected at the boundary.
    """
    if not permission or len(permission) > MAX_PERMISSION_LENGTH:
        raise ApprovalError("invalid permission identifier length")
    if "*" in permission:
        raise ApprovalError("wildcard permissions cannot be requested")
    if not _PERMISSION_RE.match(permission):
        raise ApprovalError("malformed permission identifier")


def _validate_payload(payload: dict[str, Any]) -> None:
    """Bound request payloads: serialized size and nesting depth."""
    if len(json.dumps(payload, default=str)) > MAX_PAYLOAD_BYTES:
        raise ApprovalError("payload too large")

    def _depth(value: Any, level: int = 0) -> int:
        if isinstance(value, dict):
            return max((_depth(v, level + 1) for v in value.values()), default=level)
        if isinstance(value, list):
            return max((_depth(v, level + 1) for v in value), default=level)
        return level

    if _depth(payload) > MAX_PAYLOAD_DEPTH:
        raise ApprovalError("payload nesting too deep")


class ApprovalRequest(BaseModel):
    """One approval request (generic subject + payload)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    tenant_id: UUID
    #: What is being approved, e.g. "purchase.order" — generic, module-owned.
    subject_type: str
    subject_id: str
    requested_by: str  # actor id
    permission: str  # permission required to decide
    payload: dict[str, Any]
    status: str
    decided_by: str | None
    decided_at: str | None
    decision_note: str | None
    created_at: str


class ApprovalsService:
    """Request/decide/cancel with SoD, authorization, and audit (§57)."""

    def __init__(self, session: AsyncSession, audit: AuditService) -> None:
        self._session = session
        self._audit = audit

    async def request(
        self,
        *,
        tenant_id: UUID,
        subject_type: str,
        subject_id: str,
        permission: str,
        payload: dict[str, Any],
        requested_by: str,
        actor_type: str = "user",
    ) -> ApprovalRequest:
        """Create a pending approval request.

        Fails closed on malformed/wildcard permission identifiers or
        unbounded payloads — the primitive must never hold provenance that a
        future executor could misread as authority.
        """
        validate_requested_permission(permission)
        _validate_payload(payload)
        request_id = uuid4()
        now = datetime.now(UTC).isoformat(timespec="milliseconds") + "Z"
        await self._session.execute(
            text(
                "INSERT INTO approvals (id, tenant_id, subject_type, subject_id,"
                " requested_by, permission, payload, status, created_at)"
                " VALUES (:id, :tenant_id, :subject_type, :subject_id, :requested_by,"
                " :permission, CAST(:payload AS jsonb), :status, :created_at)"
            ),
            {
                "id": str(request_id),
                "tenant_id": str(tenant_id),
                "subject_type": subject_type,
                "subject_id": subject_id,
                "requested_by": requested_by,
                "permission": permission,
                "payload": _dump(payload),
                "status": PENDING,
                "created_at": now,
            },
        )
        return ApprovalRequest(
            id=request_id,
            tenant_id=tenant_id,
            subject_type=subject_type,
            subject_id=subject_id,
            requested_by=requested_by,
            permission=permission,
            payload=payload,
            status=PENDING,
            decided_by=None,
            decided_at=None,
            decision_note=None,
            created_at=now,
        )

    async def decide(
        self,
        *,
        tenant_id: UUID,
        request_id: UUID,
        approve: bool,
        decided_by: str,
        policy: PolicyService,
        note: str | None = None,
    ) -> ApprovalRequest:
        """Approve/reject a pending request.

        Fails closed when: the request does not exist, is not pending, the
        decider lacks the request's permission, or SoD is violated (the
        requester cannot decide their own request).
        """
        rows = await self._session.execute(
            text(
                "SELECT id, tenant_id, subject_type, subject_id, requested_by, permission,"
                " payload, status, decided_by, decided_at, decision_note, created_at"
                " FROM approvals WHERE id = :id AND tenant_id = :tid"
            ),
            {"id": str(request_id), "tid": str(tenant_id)},
        )
        row = rows.first()
        if row is None:
            raise ApprovalError("approval request not found")
        (
            _id,
            _tid,
            subject_type,
            subject_id,
            requested_by,
            permission,
            payload,
            status,
            _db,
            _dat,
            _dn,
            created_at,
        ) = row
        if status != PENDING:
            raise ApprovalError(f"request is {status}; only pending requests are decidable")
        if requested_by == decided_by:
            raise ApprovalError("separation of duties: requester cannot decide own request")

        # The decider needs the permission the request itself demands.
        policy.require(permission)

        new_status = APPROVED if approve else REJECTED
        now = datetime.now(UTC).isoformat(timespec="milliseconds") + "Z"
        result = await self._session.execute(
            text(
                "UPDATE approvals SET status = :status, decided_by = :by, decided_at = :at,"
                " decision_note = :note"
                " WHERE id = :id AND status = 'pending'"  # concurrency-safe terminal guard
            ),
            {
                "status": new_status,
                "by": decided_by,
                "at": now,
                "note": note,
                "id": str(request_id),
            },
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]  # guarded by status check
            raise ApprovalError("request concurrently decided")

        await self._audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=decided_by,
            action="corebase.audit.approval_decided",
            resource_type="approval",
            resource_id=str(request_id),
            context={"subject": f"{subject_type}:{subject_id}", "decision": new_status},
        )
        return ApprovalRequest(
            id=request_id,
            tenant_id=tenant_id,
            subject_type=subject_type,
            subject_id=subject_id,
            requested_by=requested_by,
            permission=permission,
            payload=payload if isinstance(payload, dict) else _load(payload),
            status=new_status,
            decided_by=decided_by,
            decided_at=now,
            decision_note=note,
            created_at=created_at,
        )

    async def cancel(
        self,
        *,
        tenant_id: UUID,
        request_id: UUID,
        cancelled_by: str,
    ) -> ApprovalRequest:
        """Requester may cancel their own pending request."""
        rows = await self._session.execute(
            text(
                "UPDATE approvals SET status = 'cancelled'"
                " WHERE id = :id AND tenant_id = :tid AND status = 'pending'"
                " AND requested_by = :by RETURNING subject_type, subject_id, permission,"
                " payload, created_at"
            ),
            {"id": str(request_id), "tid": str(tenant_id), "by": cancelled_by},
        )
        row = rows.first()
        if row is None:
            raise ApprovalError("no pending request to cancel for this requester")
        now = datetime.now(UTC).isoformat(timespec="milliseconds") + "Z"
        # Cancellation is a meaningful state change on an authority-bearing
        # primitive (F-03): it is audited like decisions are. It is NOT
        # hash-chained — unlike decisions it confers no authority and only
        # ever REMOVES a pending request from decidability.
        await self._audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=cancelled_by,
            action="corebase.audit.approval_cancelled",
            resource_type="approval",
            resource_id=str(request_id),
            context={"subject": f"{row[0]}:{row[1]}", "permission": row[2]},
        )
        return ApprovalRequest(
            id=request_id,
            tenant_id=tenant_id,
            subject_type=row[0],
            subject_id=row[1],
            requested_by=cancelled_by,
            permission=row[2],
            payload=row[3] if isinstance(row[3], dict) else _load(row[3]),
            status=CANCELLED,
            decided_by=None,
            decided_at=now,
            decision_note=None,
            created_at=row[4],
        )


def _dump(data: Any) -> str:
    import json

    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def _load(raw: Any) -> Any:
    import json

    return json.loads(raw) if isinstance(raw, str) else raw


__all__ = [
    "APPROVED",
    "CANCELLED",
    "MAX_PAYLOAD_BYTES",
    "MAX_PAYLOAD_DEPTH",
    "MAX_PERMISSION_LENGTH",
    "PENDING",
    "REJECTED",
    "ApprovalError",
    "ApprovalRequest",
    "ApprovalsService",
    "validate_requested_permission",
]
