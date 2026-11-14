"""Standalone Purchase draft retries and request discovery on PostgreSQL."""

import asyncio
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from corebase_application import create_application
from corebase_core import get_settings, tenant_session
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_purchase_orders_filter_by_archived_supplier_before_pagination():
    account = provision_account("purchase-order-supplier-filter")
    client = _client(["purchase"])
    try:
        token = login_token(client, account.slug, account.admin_email, account.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "purchase")

        def create(path, **body):
            response = client.post(f"/api/v1{path}", json=body, headers=auth)
            assert response.status_code == 201, response.text
            return response.json()

        company = create("/companies", name="Main", currency="USD")
        first = create("/purchase/vendors", org_name="First Supplier")
        second = create("/purchase/vendors", org_name="Second Supplier")
        path = "/purchase/orders"

        def order(supplier, code):
            return create(
                path,
                company_id=company["id"],
                vendor_party_id=supplier["party_id"],
                currency="USD",
                lines=[
                    {
                        "product_code": code,
                        "unit_of_measure": "each",
                        "quantity": "1",
                        "unit_price": "2",
                    }
                ],
            )

        order(first, "SKU%")
        match = order(second, "SKU%")
        order(second, "SKU-2")
        archived = client.post(f"/api/v1/purchase/vendors/{second['id']}/deactivate", headers=auth)
        assert archived.status_code == 204, archived.text

        email = "order-reader@example.test"
        password = "order-reader-password"
        seed_user(
            account.tenant_id,
            email=email,
            password=password,
            display_name="Order reader",
            permissions=("corebase.purchase.order.read",),
        )
        reader = login_token(client, account.slug, email, password)
        filters = {"vendor_party_id": second["party_id"], "q": "%", "status": "open", "limit": 1}
        result = client.get(
            f"/api/v1{path}", params=filters, headers={"Authorization": f"Bearer {reader}"}
        )
        assert result.status_code == 200, result.text
        assert [row["id"] for row in result.json()] == [match["id"]]
        assert (
            client.get(f"/api/v1{path}", params={**filters, "offset": 1}, headers=auth).json() == []
        )
    finally:
        client.aclose()


def test_purchase_creation_retries_and_request_search():
    account = provision_account("purchase-save-recovery")
    client = _client(["purchase"])
    try:
        token = login_token(client, account.slug, account.admin_email, account.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "purchase")

        def post(path, payload, headers=auth, expected=201):
            response = client.post(path, json=payload, headers=headers)
            assert response.status_code == expected, response.text
            return response.json() if expected != 204 else None

        company = post("/api/v1/companies", {"name": "Main", "currency": "USD"})
        supplier = post("/api/v1/purchase/vendors", {"org_name": "Supplier"})
        orders = "/api/v1/purchase/orders"
        rfqs = "/api/v1/purchase/rfqs"
        line = {
            "product_code": "SKU%1",
            "unit_of_measure": "each",
            "quantity": "1.000001",
            "unit_price": "2.000001",
        }
        order = {
            "company_id": company["id"],
            "vendor_party_id": supplier["party_id"],
            "currency": "USD",
            "lines": [line],
        }
        request = {
            "vendor_party_id": supplier["party_id"],
            "currency": "USD",
            "lines": [{**line, "unit_price": None}],
        }
        headers = {**auth, "Idempotency-Key": str(uuid4())}

        async def race(path, body):
            transport = httpx.ASGITransport(app=create_application(["purchase"]))
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as caller:
                a, b = await asyncio.gather(
                    caller.post(path, json=body, headers=headers),
                    caller.post(path, json=body, headers=headers),
                )
            assert a.status_code == b.status_code == 201, (a.text, b.text)
            assert a.json() == b.json()
            return a.json()

        saved_order = run(race(orders, order))
        saved_request = run(race(rfqs, request))
        assert saved_order["id"] != saved_request["id"]
        assert saved_request["lines"][0]["target_price"] is None
        for path, body in ((orders, order), (rfqs, request)):
            post(path, {**body, "currency": "EUR"}, headers, 409)
            assert len(client.get(path, headers=auth).json()) == 1

        edited = client.patch(
            f"{orders}/{saved_order['id']}",
            json={"expected_version": 1, "lines": [{**line, "quantity": "3"}]},
            headers=auth,
        )
        assert edited.status_code == 200, edited.text
        assert "since been edited" in post(orders, order, headers, 409)["detail"]

        post(f"{rfqs}/{saved_request['id']}/send", {}, expected=204)
        assert post(rfqs, request, headers)["status"] == "sent"
        second = post(
            rfqs, {**request, "lines": [{**line, "product_code": "SKU%2", "unit_price": None}]}
        )
        post(rfqs, {**request, "lines": [{**line, "product_code": "SKU-3", "unit_price": None}]})

        def search(**params):
            return client.get(rfqs, params=params, headers=auth)

        assert search(q=" sku% ", limit=1).json()[0]["id"] == saved_request["id"]
        assert search(q="sku%", limit=1, offset=1).json()[0]["id"] == second["id"]
        assert search(q="sku%", limit=1, offset=2).json() == []
        assert [row["id"] for row in search(q="%", status="draft").json()] == [second["id"]]
        assert [row["id"] for row in search(q=saved_request["id"][:8]).json()] == [
            saved_request["id"]
        ]
        assert search(status="unknown").status_code == 422
        assert search(q="x" * 201).status_code == 422

        async def verify_audit():
            async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
                for kind, saved in (("order", saved_order), ("rfq", saved_request)):
                    params = {
                        "id": saved["id"],
                        "action": f"corebase.purchase.{kind}_created",
                        "event": f"purchase.{kind}.created",
                        "field": f"{kind}_id",
                    }
                    audits = await session.scalar(
                        text(
                            "SELECT count(*) FROM audit_log "
                            "WHERE action=:action AND resource_id=:id"
                        ),
                        params,
                    )
                    events = await session.scalar(
                        text(
                            "SELECT count(*) FROM event_outbox "
                            "WHERE name=:event AND payload ->> :field = :id"
                        ),
                        params,
                    )
                    assert audits == events == 1

        run(verify_audit())
    finally:
        client.aclose()
