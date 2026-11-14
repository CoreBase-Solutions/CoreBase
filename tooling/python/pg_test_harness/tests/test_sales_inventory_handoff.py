"""Dispatch confirmed Sales orders through the real Inventory ledger."""

import asyncio
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from corebase_application import create_application
from corebase_core import get_settings, tenant_session
from pg_test_harness import PG_BIN
from pg_test_harness.tests.conftest import login_token, provision_account, run_coro, seed_user
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL binaries required")


def test_dispatch_is_atomic_authorized_and_replayable_after_delivery_and_reversal():
    modules = ["sales", "inventory"]
    tenant = provision_account("sales-dispatch")
    client = _client(modules)
    standalone = _client(["sales"])
    try:
        token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "sales")
        activate(client, token, "inventory")

        def post(path, body, expected=201):
            result = client.post(f"/api/v1{path}", json=body, headers=auth)
            assert result.status_code == expected, result.text
            return result.json() if expected != 204 else None

        def get(path):
            result = client.get(f"/api/v1{path}", headers=auth)
            assert result.status_code == 200, result.text
            return result.json()

        def warehouse(company, code):
            branch = post("/branches", {"company_id": company, "name": code})
            return post(
                "/inventory/warehouses",
                {
                    "company_id": company,
                    "branch_id": branch["id"],
                    "code": code,
                    "name": code,
                },
            )["id"]

        company = post("/companies", {"name": "Main", "currency": "USD"})["id"]
        other_company = post("/companies", {"name": "Other", "currency": "USD"})["id"]
        main = warehouse(company, "MAIN")
        alternate = warehouse(company, "ALTERNATE")
        wrong_company = warehouse(other_company, "OTHER")
        customer = post("/foundation/parties", {"party_kind": "organization", "name": "Customer"})[
            "id"
        ]

        def new_order():
            return post(
                "/sales/orders",
                {
                    "company_id": company,
                    "customer_party_id": customer,
                    "currency": "USD",
                    "lines": [
                        {
                            "product_code": code,
                            "unit_of_measure": "each",
                            "quantity": quantity,
                            "unit_price": "1",
                        }
                        for code, quantity in (
                            ("WIDGET", "1.000001"),
                            ("WIDGET", "2"),
                            ("BOLT", "1"),
                        )
                    ],
                },
            )["id"]

        order = new_order()
        order_path = f"/sales/orders/{order}"
        path = f"{order_path}/stock-shipment"
        url = f"/api/v1{path}"
        assert standalone.get(url, headers=auth).status_code == 404
        assert client.get(url).status_code == 401
        assert "Only confirmed orders" in post(path, {"warehouse_id": main}, 409)["detail"]
        post(f"{order_path}/confirm", {}, 200)
        assert get(path) is None
        assert "active Inventory product" in post(path, {"warehouse_id": main}, 409)["detail"]
        post("/foundation/units", {"code": "each", "dimension": "count"})
        products = {
            code: post(
                "/inventory/products", {"code": code, "name": code, "unit_of_measure": "each"}
            )["id"]
            for code in ("WIDGET", "BOLT")
        }
        assert "different company" in post(path, {"warehouse_id": wrong_company}, 409)["detail"]

        def receive(code, quantity):
            post(
                "/inventory/receipts",
                {
                    "warehouse_id": main,
                    "lines": [
                        {"product_id": products[code], "quantity": quantity},
                    ],
                },
            )

        receive("WIDGET", "5.000001")
        ledger_path = f"/inventory/warehouses/{main}/ledger"
        assert "not enough stock" in post(path, {"warehouse_id": main}, 409)["detail"]
        assert get("/inventory/shipments") == []
        assert len(get(ledger_path)) == 1
        receive("BOLT", "1")

        read_grants = ("corebase.sales.order.read", "corebase.inventory.shipment.read")

        def member(name, permissions):
            email = f"{name}@dispatch.test"
            seed_user(
                tenant.tenant_id,
                email=email,
                password="dispatch-member-1",
                display_name=name,
                permissions=permissions,
            )
            member_token = login_token(client, tenant.slug, email, "dispatch-member-1")
            return {"Authorization": f"Bearer {member_token}"}

        reader = member("reader", read_grants)
        assert client.get(url, headers=reader).json() is None
        assert client.post(url, json={"warehouse_id": main}, headers=reader).status_code == 403
        operator = member(
            "operator",
            (
                *read_grants,
                "corebase.inventory.shipment.manage",
                "corebase.inventory.warehouse.read",
                "corebase.inventory.catalog.read",
            ),
        )

        async def race():
            transport = ASGITransport(app=create_application(modules))
            async with AsyncClient(transport=transport, base_url="http://testserver") as concurrent:
                return await asyncio.wait_for(
                    asyncio.gather(
                        *(
                            concurrent.post(url, json={"warehouse_id": main}, headers=headers)
                            for headers in (auth, operator)
                        )
                    ),
                    timeout=30,
                )

        results = run_coro(race())
        assert sorted(result.status_code for result in results) == [200, 201], [
            r.text for r in results
        ]
        shipment = results[0].json()
        assert shipment == results[1].json() == client.get(url, headers=reader).json()
        assert shipment["number"] == "SHIP-00000001"
        assert get(order_path)["status"] == "confirmed"
        assert (
            "already has an Inventory shipment"
            in post(path, {"warehouse_id": alternate}, 409)["detail"]
        )
        movements = [row for row in get(ledger_path) if row["shipment_id"] == shipment["id"]]
        assert {row["product_id"]: (row["quantity"], row["direction"]) for row in movements} == {
            products["WIDGET"]: ("3.000001", -1),
            products["BOLT"]: ("1.000000", -1),
        }

        async def audit_entries():
            async with tenant_session(get_settings(), tenant.tenant_id, commit=False) as session:
                result = await session.execute(
                    text(
                        "SELECT resource_id, context->>'shipment_id' FROM audit_log"
                        " WHERE action = 'corebase.sales.stock_shipment_posted'"
                    )
                )
                return result.all()

        assert run_coro(audit_entries()) == [(order, shipment["id"])]
        post(f"{order_path}/deliver", {}, 204)
        assert post(path, {"warehouse_id": main}, 200) == shipment
        post(f"/inventory/shipments/{shipment['id']}/cancel", {}, 204)
        assert post(path, {"warehouse_id": main}, 200) == {**shipment, "status": "cancelled"}
        assert get(order_path)["status"] == "delivered"
        assert len(get(ledger_path)) == 6

        delivered = new_order()
        post(f"/sales/orders/{delivered}/confirm", {}, 200)
        post(f"/sales/orders/{delivered}/deliver", {}, 204)
        post(f"/sales/orders/{delivered}/stock-shipment", {"warehouse_id": main}, 409)
        other = provision_account("other-dispatch")
        other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
        activate(client, other_token, "sales")
        activate(client, other_token, "inventory")
        other_auth = {"Authorization": f"Bearer {other_token}"}
        hidden = client.get(url, headers=other_auth)
        missing = client.get(f"/api/v1/sales/orders/{uuid4()}/stock-shipment", headers=other_auth)
        assert hidden.status_code == missing.status_code == 404
        assert hidden.json() == missing.json()

        post("/modules/disable", {"module": "corebase.inventory"}, 200)
        assert client.get(url, headers=auth).status_code == 403
        assert client.post(url, json={"warehouse_id": main}, headers=auth).status_code == 403
        assert get(order_path)["status"] == "delivered"
    finally:
        standalone.aclose()
        client.aclose()
