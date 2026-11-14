"""Standalone document discovery and delivery workflows on real PostgreSQL."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import text

from corebase_contracts import Actor
from corebase_core import AuditService, PolicyService, get_settings, tenant_session
from corebase_sales.orders import ORDER_MANAGE, OrderStateError, SalesOrderService
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import activate
from pg_test_harness.tests.test_sales_order_confirmation import draft_order as draft_order
from pg_test_harness.tests.test_sales_quote_editing import quote_editor as quote_editor

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_quote_discovery_filters_before_pagination_and_treats_search_literally(quote_editor):
    _, client, auth, original, payload = quote_editor
    ids = []
    for code in ["100% SERVICE", "ordinary Service", "under_score", "back\\slash", "O'Reilly"]:
        response = client.post(
            "/api/v1/sales/quotes",
            json={**payload, "lines": [{**payload["lines"][0], "product_code": code}]},
            headers=auth,
        )
        assert response.status_code == 201
        ids.append(response.json()["id"])

    def search(**params):
        response = client.get("/api/v1/sales/quotes", params=params, headers=auth)
        assert response.status_code == 200, response.text
        return [row["id"] for row in response.json()]

    assert search(q="service", status="open", limit=1, offset=0) == [ids[0]]
    assert search(q="SERVICE", status="open", limit=1, offset=1) == [ids[1]]
    assert search(q="%") == [ids[0]]
    assert search(q="_") == [ids[2]]
    assert search(q="\\") == [ids[3]]
    assert search(q="O'Reilly") == [ids[4]]
    assert search(q="  " + original["id"][:8] + "  ") == [original["id"]]
    assert search(q="Editing Customer") == []  # Customer names are never searched implicitly.
    assert search(status="converted") == []
    assert search(q="' OR TRUE --") == []
    assert client.get("/api/v1/sales/quotes?status=delivered", headers=auth).status_code == 422
    assert (
        client.get("/api/v1/sales/quotes", params={"q": "x" * 201}, headers=auth).status_code == 422
    )


def test_order_discovery_tracks_status_reference_items_and_conversion(draft_order):
    _, client, auth, order, payload = draft_order
    path = f"/api/v1/sales/orders/{order['id']}"

    def ids(endpoint="orders", **params):
        result = client.get(f"/api/v1/sales/{endpoint}", params=params, headers=auth)
        assert result.status_code == 200, result.text
        return [row["id"] for row in result.json()]

    assert ids(q=payload["lines"][0]["product_code"].upper(), status="open") == [order["id"]]
    assert ids(q=order["id"][:8]) == [order["id"]]
    assert ids(status="confirmed") == []
    assert ids("quotes", status="converted") == [order["quote_id"]]
    assert ids("quotes", status="open") == []
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 200
    assert ids(q="so-00000001", status="confirmed") == [order["id"]]
    assert ids(status="open") == []
    assert client.post(path + "/deliver", headers=auth).status_code == 204
    assert ids(status="delivered") == [order["id"]]
    assert ids(q="%") == []
    assert client.get("/api/v1/sales/orders?status=converted", headers=auth).status_code == 422
    assert (
        client.get("/api/v1/sales/orders", params={"q": "x" * 201}, headers=auth).status_code == 422
    )


def test_search_exact_permissions_tenant_and_module_isolation(draft_order):
    account, client, auth, order, _ = draft_order
    seed_user(
        account.tenant_id,
        email="discovery-reader@example.test",
        password="correct-horse-1",
        display_name="Reader",
        permissions=("corebase.sales.order.read",),
    )
    token = login_token(client, account.slug, "discovery-reader@example.test", "correct-horse-1")
    reader = {"Authorization": f"Bearer {token}"}
    assert (
        client.get("/api/v1/sales/orders?q=Original", headers=reader).json()[0]["id"] == order["id"]
    )
    assert client.get("/api/v1/sales/quotes?q=Original", headers=reader).status_code == 403
    other = provision_account("sales-discovery-other")
    other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
    activate(client, other_token, "sales")
    other_auth = {"Authorization": f"Bearer {other_token}"}
    for endpoint in ("orders", "quotes"):
        response = client.get(f"/api/v1/sales/{endpoint}?q=Original", headers=other_auth)
        assert response.status_code == 200 and response.json() == []
    client.clear_cookies()
    assert client.get("/api/v1/sales/orders?q=Original").status_code == 401
    disabled = client.post(
        "/api/v1/modules/disable", json={"module": "corebase.sales"}, headers=auth
    )
    assert disabled.status_code == 200
    assert client.get("/api/v1/sales/orders?q=Original", headers=auth).status_code == 403


def test_delivery_is_atomic_once_and_preserves_number_lines_and_source(draft_order):
    account, client, auth, order, _ = draft_order
    path = f"/api/v1/sales/orders/{order['id']}"
    assert client.post(path + "/deliver", headers=auth).status_code == 409
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 200
    before = client.get(path, headers=auth).json()
    assert client.post(path + "/deliver", headers=auth).status_code == 204
    after = client.get(path, headers=auth).json()
    assert after["status"] == "delivered" and after["delivered_at"] is not None
    for key in ("lines", "order_number", "company_id", "quote_id", "confirmed_at"):
        assert after[key] == before[key]
    assert client.post(path + "/deliver", headers=auth).status_code == 409
    assert client.post(path + "/cancel", headers=auth).status_code == 409

    async def verify():
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            for name in ("sales.order.delivered", "sales.order.inventory-handoff"):
                count = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM event_outbox WHERE name=:name "
                            "AND payload->>'order_id'=:id"
                        ),
                        {"name": name, "id": order["id"]},
                    )
                ).scalar_one()
                assert count == 1
            count = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM audit_log "
                        "WHERE action='corebase.sales.order_delivered' "
                        "AND resource_id=:id"
                    ),
                    {"id": order["id"]},
                )
            ).scalar_one()
            assert count == 1

    run(verify())


def test_delivery_permissions_tenant_and_module_gates(draft_order):
    account, client, auth, order, _ = draft_order
    path = f"/api/v1/sales/orders/{order['id']}"
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 200
    seed_user(
        account.tenant_id,
        email="delivery-reader@example.test",
        password="correct-horse-1",
        display_name="Reader",
        permissions=("corebase.sales.order.read",),
    )
    token = login_token(client, account.slug, "delivery-reader@example.test", "correct-horse-1")
    assert (
        client.post(path + "/deliver", headers={"Authorization": f"Bearer {token}"}).status_code
        == 403
    )
    other = provision_account("sales-delivery-other")
    other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
    activate(client, other_token, "sales")
    assert (
        client.post(
            path + "/deliver", headers={"Authorization": f"Bearer {other_token}"}
        ).status_code
        == 404
    )
    client.clear_cookies()
    assert client.post(path + "/deliver").status_code == 401
    assert (
        client.post(
            "/api/v1/modules/disable", json={"module": "corebase.sales"}, headers=auth
        ).status_code
        == 200
    )
    assert client.post(path + "/deliver", headers=auth).status_code == 403


def test_concurrent_delivery_emits_one_handoff(draft_order):
    account, client, auth, order, _ = draft_order
    assert (
        client.post(
            f"/api/v1/sales/orders/{order['id']}/confirm", json={}, headers=auth
        ).status_code
        == 200
    )
    actor = Actor(type="user", id="delivery-race")
    policy = PolicyService(
        actor=actor, tenant_id=account.tenant_id, permissions=frozenset({ORDER_MANAGE})
    )

    async def deliver():
        try:
            async with tenant_session(get_settings(), account.tenant_id) as session:
                await SalesOrderService(session).deliver_order(
                    tenant_id=account.tenant_id,
                    policy=policy,
                    audit=AuditService(session),
                    actor=actor,
                    actor_id=actor.id,
                    order_id=UUID(order["id"]),
                )
            return True
        except OrderStateError:
            return False

    async def race():
        assert sorted(await asyncio.gather(deliver(), deliver())) == [False, True]
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            count = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM event_outbox "
                        "WHERE name='sales.order.inventory-handoff' "
                        "AND payload->>'order_id'=:id"
                    ),
                    {"id": order["id"]},
                )
            ).scalar_one()
            assert count == 1

    run(race())
