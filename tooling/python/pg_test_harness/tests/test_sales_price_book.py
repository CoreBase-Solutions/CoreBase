"""Customer-scoped current prices through the standalone Sales API."""

import asyncio
from uuid import uuid4

import httpx
import pytest

from corebase_application import create_application
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, seed_user
from pg_test_harness.tests.test_sales_quote_editing import quote_editor as quote_editor

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_current_prices_are_exact_customer_scoped_and_paginated(quote_editor):
    account, client, auth, quote, _ = quote_editor
    customer = quote["party_id"]
    another = client.post(
        "/api/v1/foundation/parties",
        json={"party_kind": "organization", "name": "Another customer"},
        headers=auth,
    ).json()["id"]
    path = "/api/v1/sales/prices"
    prior_id = None
    for party, code, price in (
        (customer, "SKU%1", "1.000001"),
        (customer, "SKU%1", "2.000002"),
        (customer, "SKU_2", "3.000003"),
        (another, "SKU%1", "4.000004"),
    ):
        response = client.post(
            path,
            json={
                "party_id": party,
                "product_code": code,
                "unit_price": price,
                "currency": "USD",
            },
            headers=auth,
        )
        assert response.status_code == 201, response.text
        if price == "1.000001":
            prior_id = client.get(path, params={"party_id": customer}, headers=auth).json()[0]["id"]

    def get(headers=auth, **filters):
        return client.get(path, params={"party_id": customer, **filters}, headers=headers)

    response = get(q="sku%")
    assert response.status_code == 200, response.text
    row = response.json()[0]
    current_id = row.pop("id")
    assert row == {"product_code": "SKU%1", "unit_price": "2.000002", "currency": "USD"}
    assert get(limit=1, offset=1).json()[0]["product_code"] == "SKU_2"
    assert get(party_id=uuid4()).json() == []
    assert get(headers={}).status_code == 401
    seed_user(
        account.tenant_id,
        email="prices-denied@example.test",
        password="correct-horse-1",
        display_name="No pricing read",
        permissions=("corebase.sales.pricing.manage",),
    )
    token = login_token(client, account.slug, "prices-denied@example.test", "correct-horse-1")
    assert get(headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert prior_id is not None
    assert client.delete(f"{path}/{prior_id}", headers=auth).status_code == 204
    assert get(q="sku%").json()[0]["id"] == current_id
    for _ in range(2):
        assert client.delete(f"{path}/{current_id}", headers=auth).status_code == 204
    assert get(q="sku%").json() == []
    assert (
        client.post(
            f"{path}/resolve", json={"party_id": customer, "product_code": "SKU%1"}, headers=auth
        ).json()
        is None
    )
    assert get(party_id=another).json()[0]["unit_price"] == "4.000004"


def test_price_writes_respect_the_row_the_editor_opened(quote_editor):
    _, client, auth, quote, _ = quote_editor
    path = "/api/v1/sales/prices"
    payload = {
        "party_id": quote["party_id"],
        "product_code": "SKU",
        "currency": "USD",
        "unit_price": "1.000001",
        "expected_price_id": None,
    }

    def current():
        response = client.get(path, params={"party_id": quote["party_id"]}, headers=auth)
        assert response.status_code == 200, response.text
        return response.json()

    invalid = client.post(path, json={**payload, "currency": "ßUS"}, headers=auth)
    assert invalid.status_code == 409, invalid.text
    assert current() == []
    saved = client.post(path, json=payload, headers=auth)
    assert saved.status_code == 201, saved.text
    [original] = current()
    duplicate = client.post(path, json={**payload, "unit_price": "9"}, headers=auth)
    assert duplicate.status_code == 409, duplicate.text
    assert current() == [original]

    async def edit_in_two_tabs():
        transport = httpx.ASGITransport(app=create_application(["sales"]))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as editor:
            responses = await asyncio.gather(
                *(
                    editor.post(
                        path,
                        json={**payload, "expected_price_id": original["id"], "unit_price": amount},
                        headers=auth,
                    )
                    for amount in ("2.000002", "3.000003")
                )
            )
        assert sorted(response.status_code for response in responses) == [201, 409]
        return next(response.json()["unit_price"] for response in responses if response.is_success)

    winner = run(edit_in_two_tabs())
    [updated] = current()
    assert updated["id"] != original["id"]
    assert updated["unit_price"] == winner
    assert client.delete(f"{path}/{updated['id']}", headers=auth).status_code == 204
    stale = client.post(path, json={**payload, "expected_price_id": updated["id"]}, headers=auth)
    assert stale.status_code == 409, stale.text
    assert current() == []
    assert client.post(path, json=payload, headers=auth).status_code == 201
