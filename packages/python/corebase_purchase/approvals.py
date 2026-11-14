"""Small order-scoped adapter to the existing Core approval primitive."""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import ApprovalsService, AuditService, PolicyService

from .orders import (
    APPROVAL_THRESHOLD,
    ORDER_MANAGE,
    ORDER_READ,
    OrderError,
    OrderNotFoundError,
    PurchaseOrderService,
    po_total_exact,
)

APPROVAL_READ = "corebase.approvals.read"
APPROVAL_REQUEST = "corebase.approvals.request"


class PurchaseApprovalService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def status(
        self, *, order_id: UUID, policy: PolicyService, actor_id: str
    ) -> dict[str, Any]:
        for permission in (ORDER_READ, ORDER_MANAGE, APPROVAL_READ):
            policy.require(permission)
        order = await PurchaseOrderService(self._session).get_order(order_id)
        if order is None:
            raise OrderNotFoundError("order not found")
        if order["status"] != "open":
            raise OrderError("Only draft orders accept approval requests. Reload the order.")
        required = po_total_exact(order["lines"]) > APPROVAL_THRESHOLD
        version = order["draft_version"]
        row = (
            await self._session.execute(
                text(
                    "SELECT id, status, requested_by FROM approvals WHERE tenant_id=:tid "
                    "AND subject_type='purchase.order' AND subject_id=:oid "
                    "AND permission=:permission "
                    "AND COALESCE(payload->>'draft_version', '1')=:version "
                    "ORDER BY CASE status WHEN 'approved' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END, "
                    "created_at DESC, id DESC LIMIT 1"
                ),
                {
                    "tid": str(policy.tenant_id),
                    "oid": str(order_id),
                    "permission": ORDER_MANAGE,
                    "version": str(version),
                },
            )
        ).first()
        return {
            "required": required,
            "draft_version": version,
            "request_id": str(row[0]) if row else None,
            "status": str(row[1]) if row else None,
            "can_decide": bool(required and row and row[1] == "pending" and row[2] != actor_id),
        }

    async def request(
        self,
        *,
        order_id: UUID,
        policy: PolicyService,
        actor_id: str,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        for permission in (ORDER_READ, ORDER_MANAGE, APPROVAL_READ, APPROVAL_REQUEST):
            policy.require(permission)
        # Serializes repeat requests and all order state transitions. An identical
        # replay reuses a pending/approved request instead of planting duplicates.
        row = (
            await self._session.execute(
                text("SELECT draft_version FROM purchase_orders WHERE id=:oid FOR UPDATE"),
                {"oid": str(order_id)},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("order not found")
        version = int(row[0])
        if expected_version is not None and version != expected_version:
            raise OrderError("This draft changed. Reload the order before requesting approval.")
        current = await self.status(order_id=order_id, policy=policy, actor_id=actor_id)
        if not current["required"]:
            raise OrderError("This order does not require approval.")
        if current["status"] in ("pending", "approved"):
            return current
        audit = AuditService(self._session)
        request = await ApprovalsService(self._session, audit).request(
            tenant_id=policy.tenant_id,
            subject_type="purchase.order",
            subject_id=str(order_id),
            permission=ORDER_MANAGE,
            payload={"draft_version": version},
            requested_by=actor_id,
        )
        await audit.record(
            tenant_id=policy.tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.order_approval_requested",
            resource_type="purchase_order",
            resource_id=str(order_id),
            context={"approval_request_id": str(request.id), "draft_version": version},
        )
        return await self.status(order_id=order_id, policy=policy, actor_id=actor_id)
