"""The browser quotation flow works with Sales selected alone on real PostgreSQL."""

import pytest

from pg_test_harness import PG_BIN
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_sales_quotation_create_reopen_permissions_and_isolation(api_env):
    tenant = provision_account("quote-workspace")
    client = _client(["sales"])
    try:
        token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "sales")
        customer = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "organization", "name": "Quotation Customer"},
            headers=auth,
        )
        assert customer.status_code == 201, customer.text
        payload = {
            "party_id": customer.json()["id"],
            "currency": "USD",
            "lines": [
                {
                    "product_code": "Consulting",
                    "unit_of_measure": "hour",
                    "quantity": "0.1",
                    "unit_price": "0.2",
                },
                {
                    "product_code": "Service",
                    "unit_of_measure": "each",
                    "quantity": "0.000001",
                    "unit_price": "0.000001",
                },
            ],
        }
        created = client.post("/api/v1/sales/quotes", json=payload, headers=auth)
        assert created.status_code == 201, created.text
        qid = created.json()["id"]
        reopened = client.get(f"/api/v1/sales/quotes/{qid}", headers=auth)
        assert reopened.status_code == 200
        assert reopened.json() == created.json()
        persisted = {line["product_code"]: line for line in reopened.json()["lines"]}
        assert persisted["Consulting"]["quantity"] == "0.100000"
        assert persisted["Consulting"]["unit_price"] == "0.200000"
        assert persisted["Service"]["quantity"] == "0.000001"
        assert persisted["Service"]["unit_price"] == "0.000001"
        assert reopened.json()["status"] == "open"
        assert (
            client.get("/api/v1/sales/quotes?limit=26&offset=0", headers=auth).json()[0]["id"]
            == qid
        )
        assert client.get("/api/v1/crm/contacts", headers=auth).status_code == 404
        assert client.get("/api/v1/inventory/products", headers=auth).status_code == 404

        invalid = {**payload, "lines": [{**payload["lines"][0], "quantity": "0"}]}
        assert client.post("/api/v1/sales/quotes", json=invalid, headers=auth).status_code == 422
        assert len(client.get("/api/v1/sales/quotes", headers=auth).json()) == 1

        seed_user(
            tenant.tenant_id,
            email="quote-reader@example.test",
            password="correct-horse-1",
            display_name="Reader",
            permissions=("corebase.sales.quote.read", "corebase.foundation.parties.read"),
        )
        client.clear_cookies()
        reader = login_token(client, tenant.slug, "quote-reader@example.test", "correct-horse-1")
        reader_auth = {"Authorization": f"Bearer {reader}"}
        assert client.get(f"/api/v1/sales/quotes/{qid}", headers=reader_auth).status_code == 200
        assert (
            client.post("/api/v1/sales/quotes", json=payload, headers=reader_auth).status_code
            == 403
        )

        other = provision_account("quote-other")
        client.clear_cookies()
        other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
        activate(client, other_token, "sales")
        other_auth = {"Authorization": f"Bearer {other_token}"}
        assert client.get(f"/api/v1/sales/quotes/{qid}", headers=other_auth).status_code == 404
        assert client.get("/api/v1/sales/quotes", headers=other_auth).json() == []
    finally:
        client.aclose()
