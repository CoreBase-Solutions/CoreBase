"""Purchase-only receipt status, exact access and concurrent recovery."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import text

from corebase_contracts import Actor
from corebase_core import AuditService, PolicyService, get_settings, tenant_session
from corebase_purchase.orders import ORDER_MANAGE, PurchaseOrderService
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import (
    clear_cookies_of,
    login_token,
    provision_account,
    seed_user,
)
from pg_test_harness.tests.test_module_composition import activate
from pg_test_harness.tests.test_purchase_order_confirmation import draft_order as draft_order
from pg_test_harness.tests.test_purchase_workspace import purchase_workspace as purchase_workspace

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_confirmed_order_receipt_is_standalone_and_discoverable(draft_order):
    account, client, auth, order, payload = draft_order
    path = f"/api/v1/purchase/orders/{order['id']}"
    assert client.post(path + "/receive", json={}, headers=auth).status_code == 409
    confirmed = client.post(path + "/confirm", json={}, headers=auth)
    assert confirmed.status_code == 200, confirmed.text
    awaiting = client.get("/api/v1/purchase/orders?receipt_status=awaiting", headers=auth).json()
    assert [item["id"] for item in awaiting] == [order["id"]]
    receipt = client.post(path + "/receive", json={"note": " Delivery note 123 "}, headers=auth)
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()["receipt_note"] == "Delivery note 123"
    replay = client.post(path + "/receive", json={"note": "Delivery note 123"}, headers=auth)
    assert replay.status_code == 200, replay.text
    assert replay.json() == receipt.json()
    changed = client.post(path + "/receive", json={"note": "Changed note"}, headers=auth)
    assert changed.status_code == 409, changed.text
    saved = client.get(path, headers=auth).json()
    assert saved["status"] == "confirmed" and saved["po_number"] == confirmed.json()["po_number"]
    assert saved["received_at"] == receipt.json()["received_at"]
    assert saved["lines"] == order["lines"]
    assert client.get("/api/v1/purchase/orders?receipt_status=awaiting", headers=auth).json() == []
    received = client.get("/api/v1/purchase/orders?receipt_status=received&limit=1", headers=auth)
    assert received.status_code == 200, received.text
    assert [item["id"] for item in received.json()] == [order["id"]]
    assert client.get("/api/v1/inventory/receipts", headers=auth).status_code == 404
    assert client.get("/api/v1/accounting/entries", headers=auth).status_code == 404
    draft = client.post("/api/v1/purchase/orders", json=payload, headers=auth).json()
    cancelled = f"/api/v1/purchase/orders/{draft['id']}"
    assert client.post(cancelled + "/cancel", json={}, headers=auth).status_code == 204
    assert client.post(cancelled + "/receive", json={}, headers=auth).status_code == 409

    async def verify() -> None:
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            params = {"id": order["id"]}
            audit = await session.scalar(
                text(
                    "SELECT count(*) FROM audit_log WHERE action='corebase.purchase.order_received'"
                    " AND resource_id=:id"
                ),
                params,
            )
            event = await session.scalar(
                text(
                    "SELECT count(*) FROM event_outbox WHERE name='purchase.order.received'"
                    " AND payload->>'order_id'=:id"
                ),
                params,
            )
            assert audit == event == 1
            assert await session.scalar(text("SELECT count(*) FROM inventory_stock_ledger")) == 0
            assert await session.scalar(text("SELECT count(*) FROM accounting_entries")) == 0

    run(verify())


def test_receipt_obeys_order_permissions_and_tenant_scope(draft_order):
    account, client, auth, order, _ = draft_order
    path = f"/api/v1/purchase/orders/{order['id']}"
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 200
    seed_user(
        account.tenant_id,
        email="receipt-reader@example.test",
        password="receipt-reader-test",
        display_name="Receipt reader",
        permissions=("corebase.purchase.order.read",),
    )
    clear_cookies_of(client)
    reader = login_token(client, account.slug, "receipt-reader@example.test", "receipt-reader-test")
    reader_auth = {"Authorization": f"Bearer {reader}"}
    assert client.get(path, headers=reader_auth).status_code == 200
    assert client.post(path + "/receive", json={}, headers=reader_auth).status_code == 403
    other = provision_account("purchase-receipt-other")
    clear_cookies_of(client)
    token = login_token(client, other.slug, other.admin_email, other.admin_password)
    activate(client, token, "purchase")
    result = client.post(path + "/receive", json={}, headers={"Authorization": f"Bearer {token}"})
    assert result.status_code == 404, result.text


def test_concurrent_identical_receipts_record_one_fact(draft_order):
    account, client, auth, order, _ = draft_order
    path = f"/api/v1/purchase/orders/{order['id']}"
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 200
    actor = Actor(type="user", id="receipt-race")
    policy = PolicyService(
        actor=actor, tenant_id=account.tenant_id, permissions=frozenset({ORDER_MANAGE})
    )

    async def concurrent() -> None:
        start = asyncio.Barrier(2)

        async def attempt():
            async with tenant_session(get_settings(), account.tenant_id) as session:
                await start.wait()
                return await PurchaseOrderService(session).receive_order(
                    tenant_id=account.tenant_id,
                    policy=policy,
                    audit=AuditService(session),
                    actor=actor,
                    actor_id=actor.id,
                    order_id=UUID(order["id"]),
                    note="Packing slip",
                )

        first, second = await asyncio.wait_for(asyncio.gather(attempt(), attempt()), timeout=30)
        assert first == second
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            rows = await session.scalar(
                text(
                    "SELECT count(*) FROM event_outbox WHERE name='purchase.order.received'"
                    " AND payload->>'order_id'=:id"
                ),
                {"id": order["id"]},
            )
            assert rows == 1

    run(concurrent())
