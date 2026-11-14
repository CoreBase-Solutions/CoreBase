"""Purchase's explicit stock receipt bridge on real PostgreSQL."""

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


def test_delivery_to_stock_is_explicit_tenant_scoped_and_safe_to_retry():
    modules = ["purchase", "inventory"]
    tenant = provision_account("stock-handoff")
    client = _client(modules)
    standalone = _client(["purchase"])
    try:
        token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "purchase")
        inventory_grants = activate(client, token, "inventory")

        def post(path, body, expected=201):
            result = client.post(f"/api/v1{path}", json=body, headers=auth)
            assert result.status_code == expected, result.text
            return result.json() if expected != 204 else None

        def warehouse(company, code):
            branch = post("/branches", {"company_id": company, "name": code})
            return post(
                "/inventory/warehouses",
                {"company_id": company, "branch_id": branch["id"], "code": code, "name": code},
            )["id"]

        company = post("/companies", {"name": "Main", "currency": "USD"})["id"]
        other_company = post("/companies", {"name": "Other", "currency": "USD"})["id"]
        main = warehouse(company, "MAIN")
        overflow = warehouse(company, "OVERFLOW")
        foreign_company = warehouse(other_company, "OTHER")
        vendor = post("/purchase/vendors", {"org_name": "Supplier"})["party_id"]

        def confirmed_order(unit):
            order = post(
                "/purchase/orders",
                {
                    "company_id": company,
                    "vendor_party_id": vendor,
                    "currency": "USD",
                    "lines": [
                        {
                            "product_code": "WIDGET",
                            "unit_of_measure": unit,
                            "quantity": quantity,
                            "unit_price": "1",
                        }
                        for quantity in ("2.000001", "3")
                    ],
                },
            )["id"]
            post(f"/purchase/orders/{order}/confirm", {"expected_version": 1}, 200)
            return order

        order = confirmed_order("each")
        path = f"/purchase/orders/{order}/stock-receipt"
        url = f"/api/v1{path}"
        assert client.get(url).status_code == 401
        assert standalone.get(url, headers=auth).status_code == 404
        assert "Record the supplier delivery" in post(path, {"warehouse_id": main}, 409)["detail"]
        post(f"/purchase/orders/{order}/receive", {"note": "Delivery recorded"}, 200)
        assert client.get(url, headers=auth).json() is None
        assert client.get("/api/v1/inventory/receipts", headers=auth).json() == []
        assert "active Inventory product" in post(path, {"warehouse_id": main}, 409)["detail"]
        post("/foundation/units", {"code": "each", "dimension": "count"})
        product = post(
            "/inventory/products", {"code": "WIDGET", "name": "Widget", "unit_of_measure": "each"}
        )["id"]
        mismatch = confirmed_order("box")
        post(f"/purchase/orders/{mismatch}/receive", {}, 200)
        wrong_unit = post(f"/purchase/orders/{mismatch}/stock-receipt", {"warehouse_id": main}, 409)
        assert "stock unit for WIDGET" in wrong_unit["detail"]
        assert "different company" in post(path, {"warehouse_id": foreign_company}, 409)["detail"]

        read_grants = ("corebase.purchase.order.read", "corebase.inventory.receipt.read")
        write_grants = (
            *read_grants,
            "corebase.inventory.receipt.manage",
            "corebase.inventory.warehouse.read",
            "corebase.inventory.catalog.read",
        )

        def member(name, permissions):
            email = f"{name}@handoff.test"
            seed_user(
                tenant.tenant_id,
                email=email,
                password="handoff-member-1",
                display_name=name,
                permissions=permissions,
            )
            member_token = login_token(client, tenant.slug, email, "handoff-member-1")
            return {"Authorization": f"Bearer {member_token}"}

        reader = member("reader", read_grants)
        assert client.get(url, headers=reader).json() is None
        assert client.post(url, json={"warehouse_id": main}, headers=reader).status_code == 403
        operator = member("operator", write_grants)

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
        receipt = results[0].json()
        assert results[1].json() == receipt == client.get(url, headers=reader).json()
        assert receipt["number"] == "GRN-00000001"
        assert (
            "already has an Inventory receipt"
            in post(path, {"warehouse_id": overflow}, 409)["detail"]
        )
        ledger = client.get(f"/api/v1/inventory/warehouses/{main}/ledger", headers=auth).json()
        assert [(row["receipt_id"], row["product_id"], row["quantity"]) for row in ledger] == [
            (receipt["id"], product, "5.000001")
        ]

        async def trail():
            async with tenant_session(get_settings(), tenant.tenant_id, commit=False) as session:
                audit = await session.execute(
                    text(
                        "SELECT resource_id, context->>'receipt_id' FROM audit_log"
                        " WHERE action = 'corebase.purchase.stock_receipt_posted'"
                    )
                )
                event = await session.execute(
                    text(
                        "SELECT count(*) FROM event_outbox"
                        " WHERE name = 'inventory.receipt.received'"
                    )
                )
                return audit.all(), event.scalar_one()

        audit_rows, events = run_coro(trail())
        assert audit_rows == [(order, receipt["id"])]
        assert events == 1

        other = provision_account("other-handoff")
        other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
        activate(client, other_token, "purchase")
        activate(client, other_token, "inventory")
        other_auth = {"Authorization": f"Bearer {other_token}"}
        absent = client.get(f"/api/v1/purchase/orders/{uuid4()}/stock-receipt", headers=other_auth)
        hidden = client.get(url, headers=other_auth)
        assert absent.status_code == hidden.status_code == 404
        assert absent.json() == hidden.json()

        post(f"/inventory/receipts/{receipt['id']}/cancel", {}, 204)
        assert post(path, {"warehouse_id": main}, 200) == {**receipt, "status": "cancelled"}
        assert (
            len(client.get(f"/api/v1/inventory/warehouses/{main}/ledger", headers=auth).json()) == 2
        )
        post(
            "/modules/consent/revoke",
            {"module": "corebase.inventory", "permissions": inventory_grants},
            200,
        )
        assert client.get(url, headers=auth).status_code == 403
        assert client.post(url, json={"warehouse_id": main}, headers=auth).status_code == 403
        assert client.get(f"/api/v1/purchase/orders/{order}", headers=auth).status_code == 200
    finally:
        standalone.aclose()
        client.aclose()
