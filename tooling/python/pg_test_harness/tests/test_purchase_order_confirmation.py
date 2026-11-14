"""Stored-company numbering, approval gates and confirmation races on real PostgreSQL."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import text

from corebase_business_foundation import NumberingService
from corebase_contracts import Actor
from corebase_core import AuditService, PolicyService, get_settings, tenant_session
from corebase_purchase.orders import ORDER_MANAGE, OrderStateError, PurchaseOrderService
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import activate
from pg_test_harness.tests.test_purchase_workspace import purchase_workspace as purchase_workspace

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def company(client, auth, name="Other company"):
    result = client.post("/api/v1/companies", json={"name": name}, headers=auth)
    assert result.status_code == 201
    return result.json()["id"]


@pytest.fixture
def draft_order(purchase_workspace):
    account, client, auth, _, _, payload = purchase_workspace
    result = client.post("/api/v1/purchase/orders", json=payload, headers=auth)
    assert result.status_code == 201
    return account, client, auth, result.json(), payload


def series(account, cid, prefix="PO", active=True):
    async def setup():
        async with tenant_session(get_settings(), account.tenant_id) as session:
            numbering = NumberingService(session)
            await numbering.ensure_series(
                tenant_id=account.tenant_id, company_id=UUID(cid), doc_type="PO", prefix=prefix
            )
            if not active:
                await numbering.deactivate_series(
                    tenant_id=account.tenant_id, company_id=UUID(cid), doc_type="PO"
                )

    run(setup())


def counters(account):
    async def read():
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT company_id, counter, active FROM number_series WHERE doc_type='PO'"
                    )
                )
            ).all()
            return {str(row[0]): (row[1], row[2]) for row in rows}

    return run(read())


@pytest.mark.parametrize("target", ["vendor", "party"])
def test_inactive_supplier_blocks_confirmation_without_blocking_cancellation(draft_order, target):
    account, client, auth, order, _ = draft_order
    path = f"/api/v1/purchase/orders/{order['id']}"
    supplier = client.get(
        "/api/v1/purchase/vendors", params={"party_id": order["vendor_party_id"]}, headers=auth
    ).json()[0]
    deactivate = (
        f"/api/v1/purchase/vendors/{supplier['id']}/deactivate"
        if target == "vendor"
        else f"/api/v1/foundation/parties/{supplier['party_id']}/deactivate"
    )
    assert client.post(deactivate, json={}, headers=auth).status_code == 204
    assert client.get(path + "/confirmation", headers=auth).json()["vendor_available"] is False
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 409
    assert counters(account) == {}
    assert client.post(path + "/cancel", json={}, headers=auth).status_code == 204


def test_legacy_empty_order_does_not_allocate_a_number(draft_order):
    account, client, auth, order, _ = draft_order
    actor = Actor(type="user", id="legacy-empty")
    policy = PolicyService(
        actor=actor, tenant_id=account.tenant_id, permissions=frozenset({ORDER_MANAGE})
    )

    async def create():
        async with tenant_session(get_settings(), account.tenant_id) as session:
            return await PurchaseOrderService(session).create_order(
                tenant_id=account.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=actor,
                actor_id=actor.id,
                vendor_party_id=UUID(order["vendor_party_id"]),
                company_id=UUID(order["company_id"]),
                currency="USD",
                lines=[],
            )

    oid = run(create())
    path = f"/api/v1/purchase/orders/{oid}"
    assert client.get(path + "/confirmation", headers=auth).json()["has_items"] is False
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 409
    assert counters(account) == {}


def test_confirmation_binds_to_stored_company_and_preserves_custom_numbering(draft_order):
    account, client, auth, order, _ = draft_order
    cid = order["company_id"]
    other = company(client, auth, "Second Company")
    series(account, cid, "A")
    series(account, other, "B")
    path = f"/api/v1/purchase/orders/{order['id']}"
    assert (
        client.post(path + "/confirm", json={"company_id": other}, headers=auth).status_code == 409
    )
    assert counters(account) == {cid: (0, True), other: (0, True)}
    confirmed = client.post(path + "/confirm", json={}, headers=auth)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["po_number"] == "A-00000001"
    saved = client.get(path, headers=auth).json()
    assert saved["company_id"] == cid and saved["status"] == "confirmed" and saved["confirmed_at"]
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 409
    assert counters(account) == {cid: (1, True), other: (0, True)}

    async def verify():
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            audits = (
                await session.execute(
                    text(
                        "SELECT context FROM audit_log "
                        "WHERE action='corebase.purchase.order_confirmed' AND resource_id=:id"
                    ),
                    {"id": order["id"]},
                )
            ).all()
            events = (
                await session.execute(
                    text(
                        "SELECT payload FROM event_outbox "
                        "WHERE name='purchase.order.confirmed' AND payload->>'order_id'=:id"
                    ),
                    {"id": order["id"]},
                )
            ).all()
            assert len(audits) == len(events) == 1
            assert audits[0][0]["company_id"] == events[0][0]["company_id"] == cid

    run(verify())


def test_readiness_is_read_only_and_first_confirmation_creates_default_series(draft_order):
    account, client, auth, order, _ = draft_order
    path = f"/api/v1/purchase/orders/{order['id']}"
    state = client.get(path + "/confirmation", headers=auth)
    assert state.status_code == 200
    assert state.json() == {
        "draft_version": 1,
        "edit_available": True,
        "has_items": True,
        "vendor_available": True,
        "approval_required": False,
        "approval_available": False,
        "numbering_available": True,
    }
    assert counters(account) == {}
    result = client.post(path + "/confirm", json={}, headers=auth)
    assert result.status_code == 200 and result.json()["po_number"] == "PO-00000001"
    assert counters(account) == {order["company_id"]: (1, True)}
    assert client.get(path, headers=auth).json()["cancelled_at"] is None


def test_disabled_number_series_is_not_reenabled(draft_order):
    account, client, auth, order, _ = draft_order
    series(account, order["company_id"], "CUSTOM", active=False)
    path = f"/api/v1/purchase/orders/{order['id']}"
    assert client.get(path + "/confirmation", headers=auth).json()["numbering_available"] is False
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 409
    assert counters(account) == {order["company_id"]: (0, False)}
    assert client.get(path, headers=auth).json()["status"] == "open"


def test_exact_threshold_and_existing_approval_with_separation_of_duties(draft_order):
    account, client, auth, order, payload = draft_order
    large = client.post(
        "/api/v1/purchase/orders",
        json={
            "vendor_party_id": payload["vendor_party_id"],
            "company_id": order["company_id"],
            "currency": "USD",
            "lines": [
                {
                    "product_code": "Main",
                    "unit_of_measure": "each",
                    "quantity": "1",
                    "unit_price": "1000000",
                },
                {
                    "product_code": "Dust",
                    "unit_of_measure": "each",
                    "quantity": "0.000001",
                    "unit_price": "0.000001",
                },
            ],
        },
        headers=auth,
    ).json()
    path = f"/api/v1/purchase/orders/{large['id']}"
    assert client.get(path + "/confirmation", headers=auth).json()["approval_required"] is True
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 409
    assert counters(account) == {}
    seed_user(
        account.tenant_id,
        email="approver@example.test",
        password="correct-horse-1",
        display_name="Approver",
        permissions=(ORDER_MANAGE, "corebase.purchase.rfq.manage"),
    )
    approver = login_token(client, account.slug, "approver@example.test", "correct-horse-1")
    client.clear_cookies()
    approver_auth = {"Authorization": f"Bearer {approver}"}

    def request(permission):
        result = client.post(
            "/api/v1/approvals",
            json={
                "subject_type": "purchase.order",
                "subject_id": large["id"],
                "permission": permission,
            },
            headers=auth,
        )
        assert result.status_code == 201, result.text
        return result.json()["id"]

    wrong = request("corebase.purchase.rfq.manage")
    assert (
        client.post(
            f"/api/v1/approvals/{wrong}/decision", json={"approve": True}, headers=approver_auth
        ).status_code
        == 200
    )
    assert client.get(path + "/confirmation", headers=auth).json()["approval_available"] is False
    correct = request(ORDER_MANAGE)
    assert (
        client.post(
            f"/api/v1/approvals/{correct}/decision", json={"approve": True}, headers=auth
        ).status_code
        == 409
    )
    assert client.get(path + "/confirmation", headers=auth).json()["approval_available"] is False
    assert (
        client.post(
            f"/api/v1/approvals/{correct}/decision", json={"approve": True}, headers=approver_auth
        ).status_code
        == 200
    )
    assert client.get(path + "/confirmation", headers=auth).json()["approval_available"] is True
    assert (
        client.post(
            path + "/confirm", json={"approval_request_id": wrong}, headers=auth
        ).status_code
        == 409
    )
    result = client.post(path + "/confirm", json={}, headers=auth)
    assert result.status_code == 200, result.text
    assert result.json()["po_number"] == "PO-00000001"


def test_confirmation_permissions_isolation_and_module_gate(draft_order):
    account, client, auth, order, _ = draft_order
    path = f"/api/v1/purchase/orders/{order['id']}"
    client.clear_cookies()
    assert client.post(path + "/confirm", json={}).status_code == 401
    assert client.get(path + "/confirmation").status_code == 401
    seed_user(
        account.tenant_id,
        email="confirm-reader@example.test",
        password="correct-horse-1",
        display_name="Reader",
        permissions=("corebase.purchase.order.read",),
    )
    reader = login_token(client, account.slug, "confirm-reader@example.test", "correct-horse-1")
    reader_auth = {"Authorization": f"Bearer {reader}"}
    assert client.post(path + "/confirm", json={}, headers=reader_auth).status_code == 403
    assert client.get(path + "/confirmation", headers=reader_auth).status_code == 403
    client.clear_cookies()
    other = provision_account("confirm-other")
    token = login_token(client, other.slug, other.admin_email, other.admin_password)
    activate(client, token, "purchase")
    other_auth = {"Authorization": f"Bearer {token}"}
    assert client.post(path + "/confirm", json={}, headers=other_auth).status_code == 404
    assert client.get(path + "/confirmation", headers=other_auth).status_code == 404
    client.clear_cookies()
    assert (
        client.post(
            "/api/v1/modules/disable", json={"module": "corebase.purchase"}, headers=auth
        ).status_code
        == 200
    )
    assert client.post(path + "/confirm", json={}, headers=auth).status_code == 403
    assert client.get(path + "/confirmation", headers=auth).status_code == 403
    assert counters(account) == {}


def test_concurrent_confirmation_allocates_one_number(draft_order):
    account, client, auth, order, _ = draft_order
    actor = Actor(type="user", id="confirm-race-proof")
    policy = PolicyService(
        actor=actor, tenant_id=account.tenant_id, permissions=frozenset({ORDER_MANAGE})
    )

    async def confirm():
        try:
            async with tenant_session(get_settings(), account.tenant_id) as session:
                await PurchaseOrderService(session).confirm_order(
                    tenant_id=account.tenant_id,
                    policy=policy,
                    audit=AuditService(session),
                    actor=actor,
                    actor_id=actor.id,
                    order_id=UUID(order["id"]),
                )
            return "confirmed"
        except OrderStateError:
            return "conflict"

    async def race():
        assert sorted(await asyncio.gather(confirm(), confirm())) == ["confirmed", "conflict"]

    run(race())
    assert counters(account) == {order["company_id"]: (1, True)}
    assert (
        client.get(f"/api/v1/purchase/orders/{order['id']}", headers=auth).json()["po_number"]
        == "PO-00000001"
    )


def test_confirmation_and_cancellation_have_one_winner(draft_order):
    account, client, auth, order, _ = draft_order
    actor = Actor(type="user", id="cancel-confirm-proof")
    policy = PolicyService(
        actor=actor, tenant_id=account.tenant_id, permissions=frozenset({ORDER_MANAGE})
    )

    async def change(confirm):
        try:
            async with tenant_session(get_settings(), account.tenant_id) as session:
                service = PurchaseOrderService(session)
                kwargs = dict(
                    tenant_id=account.tenant_id,
                    policy=policy,
                    audit=AuditService(session),
                    actor=actor,
                    actor_id=actor.id,
                    order_id=UUID(order["id"]),
                )
                if confirm:
                    await service.confirm_order(**kwargs)
                else:
                    await service.cancel_order(**kwargs)
            return True
        except OrderStateError:
            return False

    async def race():
        assert sorted(await asyncio.gather(change(True), change(False))) == [False, True]

    run(race())
    saved = client.get(f"/api/v1/purchase/orders/{order['id']}", headers=auth).json()
    if saved["status"] == "confirmed":
        assert saved["po_number"] and counters(account) == {order["company_id"]: (1, True)}
    else:
        assert (
            saved["status"] == "cancelled"
            and saved["po_number"] is None
            and counters(account) == {}
        )


def test_different_orders_initialize_one_company_series_concurrently(draft_order):
    account, client, auth, order, payload = draft_order
    other = client.post(
        "/api/v1/purchase/orders",
        json={
            "vendor_party_id": payload["vendor_party_id"],
            "company_id": order["company_id"],
            "currency": "USD",
            "lines": payload["lines"],
        },
        headers=auth,
    ).json()
    actor = Actor(type="user", id="series-race-proof")
    policy = PolicyService(
        actor=actor, tenant_id=account.tenant_id, permissions=frozenset({ORDER_MANAGE})
    )

    async def confirm(oid):
        async with tenant_session(get_settings(), account.tenant_id) as session:
            return await PurchaseOrderService(session).confirm_order(
                tenant_id=account.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=actor,
                actor_id=actor.id,
                order_id=UUID(oid),
            )

    async def race():
        results = await asyncio.gather(confirm(order["id"]), confirm(other["id"]))
        assert {result["po_number"] for result in results} == {"PO-00000001", "PO-00000002"}

    run(race())
    assert counters(account) == {order["company_id"]: (2, True)}
