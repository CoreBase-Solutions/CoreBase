"""Purchase draft revisions guard edits and approval of reviewed items."""

import asyncio
from decimal import Decimal
from uuid import UUID

import pytest

from corebase_contracts import Actor
from corebase_core import AuditService, PolicyService, get_settings, tenant_session
from corebase_purchase.orders import (
    ORDER_MANAGE,
    ORDER_READ,
    OrderStateError,
    PurchaseOrderService,
    po_total_exact,
)
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, seed_user
from pg_test_harness.tests.test_purchase_order_approvals import PERMISSIONS
from pg_test_harness.tests.test_purchase_order_approvals import approval_order as approval_order
from pg_test_harness.tests.test_purchase_order_confirmation import counters
from pg_test_harness.tests.test_purchase_order_confirmation import draft_order as draft_order
from pg_test_harness.tests.test_purchase_workspace import purchase_workspace as purchase_workspace

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_stale_edit_and_stale_confirmation_cannot_change_a_saved_draft(draft_order):
    account, client, auth, order, payload = draft_order
    path = f"/api/v1/purchase/orders/{order['id']}"
    assert order["draft_version"] == 1
    lines = list(reversed(payload["lines"]))
    lines[0]["product_code"] = "Revised first item"
    saved = client.patch(path, json={"expected_version": 1, "lines": lines}, headers=auth)
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data["draft_version"] == 2 and data["status"] == "open"
    assert data["company_id"] == order["company_id"] and data["currency"] == order["currency"]
    assert [line["product_code"] for line in data["lines"]] == [
        "Revised first item",
        "First service",
    ]
    assert po_total_exact(data["lines"]) == Decimal("0.020000000001")
    assert client.get(path, headers=auth).json() == data
    stale = client.patch(path, json={"expected_version": 1, "lines": lines}, headers=auth)
    assert stale.status_code == 409, stale.text
    wrong_version = client.post(path + "/confirm", json={"expected_version": 1}, headers=auth)
    assert wrong_version.status_code == 409, wrong_version.text
    assert counters(account) == {}
    current = client.post(path + "/confirm", json={"expected_version": 2}, headers=auth)
    assert current.status_code == 200, current.text
    assert (
        client.patch(path, json={"expected_version": 2, "lines": lines}, headers=auth).status_code
        == 409
    )


def test_approval_applies_only_to_the_reviewed_revision(approval_order):
    account, client, auth, order = approval_order
    path = f"/api/v1/purchase/orders/{order['id']}"
    lines = [{**line} for line in order["lines"]]
    lines[0]["product_code"] = "Revised high value item"
    edited = client.patch(path, json={"expected_version": 1, "lines": lines}, headers=auth)
    assert edited.status_code == 200, edited.text
    stale = client.post(path + "/approval", json={"expected_version": 1}, headers=auth)
    assert stale.status_code == 409, stale.text
    old_approval = client.post(
        "/api/v1/approvals",
        json={
            "subject_type": "purchase.order",
            "subject_id": order["id"],
            "permission": "corebase.purchase.order.manage",
            "payload": {"draft_version": 1},
        },
        headers=auth,
    )
    assert old_approval.status_code == 201, old_approval.text
    old_id = old_approval.json()["id"]
    seed_user(
        account.tenant_id,
        email="draft-review@example.test",
        password="draft-review-test",
        display_name="Draft reviewer",
        permissions=PERMISSIONS[:-1],
    )
    token = login_token(client, account.slug, "draft-review@example.test", "draft-review-test")
    review_auth = {"Authorization": f"Bearer {token}"}
    approved = client.post(
        f"/api/v1/approvals/{old_id}/decision", json={"approve": True}, headers=review_auth
    )
    assert approved.status_code == 200, approved.text
    rejected = client.post(
        path + "/confirm", json={"expected_version": 2, "approval_request_id": old_id}, headers=auth
    )
    assert rejected.status_code == 409, rejected.text
    current = client.post(path + "/approval", json={"expected_version": 2}, headers=auth)
    assert current.status_code == 200, current.text
    assert current.json()["draft_version"] == 2 and current.json()["request_id"] != old_id
    assert client.get(path + "/confirmation", headers=auth).json()["edit_available"] is False
    locked = client.patch(path, json={"expected_version": 2, "lines": lines}, headers=auth)
    assert locked.status_code == 409, locked.text
    assert "locked for approval" in locked.json()["detail"]
    current_id = current.json()["request_id"]
    approved = client.post(
        f"/api/v1/approvals/{current_id}/decision", json={"approve": True}, headers=review_auth
    )
    assert approved.status_code == 200, approved.text
    confirmed = client.post(path + "/confirm", json={"expected_version": 2}, headers=auth)
    assert confirmed.status_code == 200, confirmed.text


def test_two_editors_cannot_replace_the_same_draft_revision(draft_order):
    account, client, auth, order, payload = draft_order
    actor = Actor(type="user", id="purchase-edit-race")
    policy = PolicyService(
        actor=actor,
        tenant_id=account.tenant_id,
        permissions=frozenset({ORDER_READ, ORDER_MANAGE}),
    )

    async def race() -> list[str]:
        start = asyncio.Barrier(2)

        async def save(product: str) -> str:
            try:
                async with tenant_session(get_settings(), account.tenant_id) as session:
                    await start.wait()
                    await PurchaseOrderService(session).edit_draft(
                        tenant_id=account.tenant_id,
                        policy=policy,
                        audit=AuditService(session),
                        actor=actor,
                        actor_id=actor.id,
                        order_id=UUID(order["id"]),
                        expected_version=1,
                        lines=[{**payload["lines"][0], "product_code": product}],
                    )
                return product
            except OrderStateError as exc:
                assert "draft changed" in str(exc)
                return "stale"

        return list(
            await asyncio.wait_for(asyncio.gather(save("First"), save("Second")), timeout=30)
        )

    outcomes = run(race())
    assert outcomes.count("stale") == 1
    saved = client.get(f"/api/v1/purchase/orders/{order['id']}", headers=auth).json()
    assert saved["draft_version"] == 2
    assert [row["product_code"] for row in saved["lines"]] == [
        outcome for outcome in outcomes if outcome != "stale"
    ]
