"""Order-scoped approval requests reuse the Core primitive and exact authority."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from corebase_contracts import Actor
from corebase_core import PolicyService, get_settings, tenant_session
from corebase_sales.approvals import SalesApprovalService
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import activate
from pg_test_harness.tests.test_sales_order_confirmation import draft_order as draft_order
from pg_test_harness.tests.test_sales_quote_editing import quote_editor as quote_editor

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")
PERMISSIONS = (
    "corebase.sales.order.read",
    "corebase.sales.order.manage",
    "corebase.approvals.read",
    "corebase.approvals.request",
)


@pytest.fixture
def approval_order(draft_order):
    account, client, auth, order, payload = draft_order
    result = client.post(
        "/api/v1/sales/orders",
        json={
            "customer_party_id": order["customer_party_id"],
            "company_id": order["company_id"],
            "currency": "USD",
            "lines": [
                {**payload["lines"][0], "unit_price": "1000000"},
                {**payload["lines"][0], "quantity": "0.000001", "unit_price": "0.000001"},
            ],
        },
        headers=auth,
    )
    assert result.status_code == 201
    return account, client, auth, result.json()


def test_request_replay_separation_of_duties_and_confirmation(approval_order):
    account, client, auth, order = approval_order
    path = f"/api/v1/sales/orders/{order['id']}"
    assert (
        client.post(path + "/approval", json={"subject_id": str(uuid4())}, headers=auth).status_code
        == 422
    )
    assert client.get(path + "/approval", headers=auth).json() == {
        "required": True,
        "request_id": None,
        "status": None,
        "can_decide": False,
        "draft_version": 1,
    }
    requested = client.post(path + "/approval", json={}, headers=auth)
    assert requested.status_code == 200
    state = requested.json()
    assert state["status"] == "pending" and state["can_decide"] is False
    assert client.post(path + "/approval", json={}, headers=auth).json() == state
    decision = f"/api/v1/approvals/{state['request_id']}/decision"
    assert client.post(decision, json={"approve": True}, headers=auth).status_code == 409
    seed_user(
        account.tenant_id,
        email="order-approver@example.test",
        password="correct-horse-1",
        display_name="Approver",
        permissions=PERMISSIONS[:-1],
    )
    token = login_token(client, account.slug, "order-approver@example.test", "correct-horse-1")
    approver = {"Authorization": f"Bearer {token}"}
    assert client.get(path + "/approval", headers=approver).json()["can_decide"] is True
    assert client.post(decision, json={"approve": True}, headers=approver).status_code == 200
    assert (
        client.post(path + "/approval", json={}, headers=auth).json()["request_id"]
        == state["request_id"]
    )
    assert client.get(path + "/confirmation", headers=auth).json()["approval_available"] is True
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 200

    async def verify():
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            count = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM audit_log "
                        "WHERE action='corebase.sales.order_approval_requested' "
                        "AND resource_id=:id"
                    ),
                    {"id": order["id"]},
                )
            ).scalar_one()
            assert count == 1

    run(verify())


def test_only_approval_for_current_revision_can_confirm_an_edited_draft(approval_order):
    account, client, auth, order = approval_order
    path = f"/api/v1/sales/orders/{order['id']}"
    lines = [{**line, "product_code": "Reviewed item"} for line in order["lines"]]
    assert (
        client.patch(path, json={"expected_version": 1, "lines": lines}, headers=auth).status_code
        == 200
    )
    seed_user(
        account.tenant_id,
        email="revision-approver@example.test",
        password="correct-horse-1",
        display_name="Approver",
        permissions=PERMISSIONS[:-1],
    )
    token = login_token(client, account.slug, "revision-approver@example.test", "correct-horse-1")
    approver = {"Authorization": f"Bearer {token}"}
    legacy = client.post(
        "/api/v1/approvals",
        json={
            "subject_type": "sales.order",
            "subject_id": order["id"],
            "permission": PERMISSIONS[1],
            "payload": {"draft_version": 2},
        },
        headers=auth,
    )
    assert legacy.status_code == 201, legacy.text
    legacy_id = legacy.json()["id"]
    assert (
        client.post(
            f"/api/v1/approvals/{legacy_id}/decision", json={"approve": True}, headers=approver
        ).status_code
        == 200
    )
    assert (
        client.post(
            path + "/confirm",
            json={"expected_version": 2, "approval_request_id": legacy_id},
            headers=auth,
        ).status_code
        == 409
    )
    assert client.post(path + "/approval", json={}, headers=auth).status_code == 409
    requested = client.post(path + "/approval", json={"expected_version": 2}, headers=auth)
    assert requested.status_code == 200, requested.text
    request_id = requested.json()["request_id"]
    assert request_id != legacy_id
    assert client.get(path + "/confirmation", headers=auth).json()["edit_available"] is False
    assert (
        client.patch(path, json={"expected_version": 2, "lines": lines}, headers=auth).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/approvals/{request_id}/decision", json={"approve": True}, headers=approver
        ).status_code
        == 200
    )
    assert (
        client.post(path + "/confirm", json={"expected_version": 2}, headers=auth).status_code
        == 200
    )


@pytest.mark.parametrize("missing", PERMISSIONS)
def test_request_requires_each_exact_permission(approval_order, missing):
    account, client, _, order = approval_order
    seed_user(
        account.tenant_id,
        email="order-requester@example.test",
        password="correct-horse-1",
        display_name="Requester",
        permissions=tuple(p for p in PERMISSIONS if p != missing),
    )
    token = login_token(client, account.slug, "order-requester@example.test", "correct-horse-1")
    auth = {"Authorization": f"Bearer {token}"}
    path = f"/api/v1/sales/orders/{order['id']}/approval"
    assert client.post(path, json={}, headers=auth).status_code == 403
    assert client.get(path, headers=auth).status_code == (
        200 if missing == PERMISSIONS[-1] else 403
    )


def test_rejection_allows_explicit_new_request_and_cancelled_orders_block_requests(approval_order):
    account, client, auth, order = approval_order
    path = f"/api/v1/sales/orders/{order['id']}"
    first = client.post(path + "/approval", json={}, headers=auth).json()
    seed_user(
        account.tenant_id,
        email="order-rejector@example.test",
        password="correct-horse-1",
        display_name="Approver",
        permissions=PERMISSIONS[:-1],
    )
    token = login_token(client, account.slug, "order-rejector@example.test", "correct-horse-1")
    assert (
        client.post(
            f"/api/v1/approvals/{first['request_id']}/decision",
            json={"approve": False},
            headers={"Authorization": f"Bearer {token}"},
        ).status_code
        == 200
    )
    assert client.get(path + "/approval", headers=auth).json()["status"] == "rejected"
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 409
    second = client.post(path + "/approval", json={}, headers=auth).json()
    assert second["status"] == "pending" and second["request_id"] != first["request_id"]
    assert client.post(path + "/cancel", headers=auth).status_code == 204
    assert client.post(path + "/approval", json={}, headers=auth).status_code == 409
    assert client.get(path + "/approval", headers=auth).status_code == 409


def test_requests_reject_low_value_orders_and_enforce_tenant_module_session_gates(draft_order):
    _, client, auth, order, _ = draft_order
    path = f"/api/v1/sales/orders/{order['id']}/approval"
    assert client.get(path, headers=auth).json()["required"] is False
    assert client.post(path, json={}, headers=auth).status_code == 409
    assert (
        client.post(f"/api/v1/sales/orders/{uuid4()}/approval", json={}, headers=auth).status_code
        == 404
    )
    other = provision_account("sales-approval-other")
    token = login_token(client, other.slug, other.admin_email, other.admin_password)
    activate(client, token, "sales")
    other_auth = {"Authorization": f"Bearer {token}"}
    assert client.get(path, headers=other_auth).status_code == 404
    assert client.post(path, json={}, headers=other_auth).status_code == 404
    client.clear_cookies()
    assert client.post(path, json={}).status_code == 401
    assert (
        client.post(
            "/api/v1/modules/disable", json={"module": "corebase.sales"}, headers=auth
        ).status_code
        == 200
    )
    assert client.get(path, headers=auth).status_code == 403
    assert client.post(path, json={}, headers=auth).status_code == 403


def test_concurrent_requests_reuse_one_pending_request(approval_order):
    account, _, _, order = approval_order
    actor = Actor(type="user", id="concurrent-requester")
    policy = PolicyService(
        actor=actor, tenant_id=account.tenant_id, permissions=frozenset(PERMISSIONS)
    )

    async def request():
        async with tenant_session(get_settings(), account.tenant_id) as session:
            return await SalesApprovalService(session).request(
                order_id=UUID(order["id"]),
                policy=policy,
                actor_id=actor.id,
            )

    async def race():
        results = await asyncio.gather(request(), request())
        assert results[0]["request_id"] == results[1]["request_id"]
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            count = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM approvals "
                        "WHERE subject_type='sales.order' AND subject_id=:id"
                    ),
                    {"id": order["id"]},
                )
            ).scalar_one()
            assert count == 1

    run(race())
