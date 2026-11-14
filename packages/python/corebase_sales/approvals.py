"""Small order-scoped adapter to the existing Core approval primitive."""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import ApprovalsService, AuditService, PolicyService

from .orders import (
    APPROVAL_DRAFT_MATCH,
    APPROVAL_THRESHOLD,
    ORDER_MANAGE,
    ORDER_READ,
    OrderError,
    OrderNotFoundError,
    SalesOrderService,
    order_total_exact,
)

APPROVAL_READ = "corebase.approvals.read"
APPROVAL_REQUEST = "corebase.approvals.request"


class SalesApprovalService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def status(
        self, *, order_id: UUID, policy: PolicyService, actor_id: str
    ) -> dict[str, Any]:
        for permission in (ORDER_READ, ORDER_MANAGE, APPROVAL_READ):
            policy.require(permission)
        order = await SalesOrderService(self._session).get_order(order_id, for_share=True)
        if order is None:
            raise OrderNotFoundError("order not found")
        if order["status"] != "open":
            raise OrderError("Only draft orders accept approval requests. Reload the order.")
        required = order_total_exact(order["lines"]) > APPROVAL_THRESHOLD
        row = (
            await self._session.execute(
                text(
                    "SELECT id, status, requested_by FROM approvals WHERE tenant_id=:tid "
                    "AND subject_type='sales.order' AND subject_id=:oid AND permission=:permission "
                    f"AND {APPROVAL_DRAFT_MATCH} "
                    "ORDER BY CASE status WHEN 'approved' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END, "
                    "created_at DESC, id DESC LIMIT 1"
                ),
                {
                    "tid": str(policy.tenant_id),
                    "oid": str(order_id),
                    "permission": ORDER_MANAGE,
                    "version": str(order["draft_version"]),
                },
            )
        ).first()
        return {
            "draft_version": order["draft_version"],
            "required": required,
            "request_id": str(row[0]) if row else None,
            "status": str(row[1]) if row else None,
            "can_decide": bool(required and row and row[1] == "pending" and row[2] != actor_id),
        }

    async def request(
        self, *, order_id: UUID, policy: PolicyService, actor_id: str, expected_version: int = 1
    ) -> dict[str, Any]:
        for permission in (ORDER_READ, ORDER_MANAGE, APPROVAL_READ, APPROVAL_REQUEST):
            policy.require(permission)
        # Serializes repeat requests and all order state transitions. An identical
        # replay reuses a pending/approved request instead of planting duplicates.
        row = (
            await self._session.execute(
                text(
                    "SELECT draft_version, draft_token FROM sales_orders WHERE id=:oid FOR UPDATE"
                ),
                {"oid": str(order_id)},
            )
        ).first()
        if row is None:
            raise OrderNotFoundError("order not found")
        if row[0] != expected_version:
            raise OrderError("This draft changed. Reload the order and review its items.")
        current = await self.status(order_id=order_id, policy=policy, actor_id=actor_id)
        if not current["required"]:
            raise OrderError("This order does not require approval.")
        if current["status"] in ("pending", "approved"):
            return current
        audit = AuditService(self._session)
        request = await ApprovalsService(self._session, audit).request(
            tenant_id=policy.tenant_id,
            subject_type="sales.order",
            subject_id=str(order_id),
            permission=ORDER_MANAGE,
            payload={
                "draft_version": expected_version,
                "draft_token": str(row[1]) if row[1] is not None else None,
            },
            requested_by=actor_id,
        )
        await audit.record(
            tenant_id=policy.tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.sales.order_approval_requested",
            resource_type="sales_order",
            resource_id=str(order_id),
            context={"approval_request_id": str(request.id)},
        )
        return await self.status(order_id=order_id, policy=policy, actor_id=actor_id)
