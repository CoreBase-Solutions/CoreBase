"""Reviewed-version conversion and replay through standalone Sales on real PostgreSQL."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import text

from corebase_contracts import Actor
from corebase_core import AuditService, PolicyService, get_settings, tenant_session
from corebase_sales.orders import OrderStateError, SalesOrderService
from corebase_sales.quotes import QuoteStateError, SalesQuoteService
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import activate
from pg_test_harness.tests.test_sales_quote_editing import quote_editor as quote_editor

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def company(client, auth, name="Conversion Company"):
    response = client.post("/api/v1/companies", json={"name": name}, headers=auth)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_conversion_replay_keeps_one_draft_with_exact_source_data(quote_editor):
    account, client, auth, quote, payload = quote_editor
    cid = company(client, auth)
    path = f"/api/v1/sales/quotes/{quote['id']}/convert"
    body = {"company_id": cid, "expected_version": 1}
    first = client.post(path, json=body, headers=auth)
    assert first.status_code == 201, first.text
    order = first.json()
    assert order["quote_id"] == quote["id"]
    assert order["customer_party_id"] == payload["party_id"]
    assert order["currency"] == payload["currency"]
    assert order["lines"] == quote["lines"]
    assert order["company_id"] == cid and order["status"] == "open"
    assert order["order_number"] is None and order["confirmed_at"] is None
    replay = client.post(path, json=body, headers=auth)
    assert replay.status_code == 200 and replay.json() == order
    current = client.get(f"/api/v1/sales/quotes/{quote['id']}", headers=auth).json()
    assert current["status"] == "converted" and current["version"] == 2
    assert current["converted_order_id"] == order["id"]
    assert len(client.get("/api/v1/sales/orders", headers=auth).json()) == 1
    assert (
        client.post(
            path, json={**body, "company_id": company(client, auth, "Other Company")}, headers=auth
        ).status_code
        == 409
    )
    assert client.post(path, json={**body, "expected_version": 2}, headers=auth).status_code == 409
    filtered = client.get(f"/api/v1/companies?company_id={cid}&limit=1", headers=auth)
    assert [row["id"] for row in filtered.json()] == [cid]

    async def verify():
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            audit = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM audit_log "
                        "WHERE action = 'corebase.sales.order_created' "
                        "AND resource_id = :oid"
                    ),
                    {"oid": order["id"]},
                )
            ).scalar_one()
            events = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM event_outbox WHERE name = 'sales.quote.converted' "
                        "AND payload->>'quote_id' = :qid"
                    ),
                    {"qid": quote["id"]},
                )
            ).scalar_one()
            assert audit == events == 1

    run(verify())


def test_stale_conversion_rejected_and_latest_customer_currency_lines_are_server_derived(
    quote_editor,
):
    _, client, auth, quote, payload = quote_editor
    cid = company(client, auth)
    path = f"/api/v1/sales/quotes/{quote['id']}"
    new_customer = client.post(
        "/api/v1/foundation/parties",
        json={"party_kind": "person", "name": "New Customer"},
        headers=auth,
    ).json()["id"]
    edited = client.patch(
        path,
        json={
            **payload,
            "expected_version": 1,
            "party_id": new_customer,
            "currency": "EUR",
            "lines": [
                {**payload["lines"][0], "quantity": "0.1", "unit_price": "0.2"},
                {
                    **payload["lines"][0],
                    "product_code": "Tiny",
                    "quantity": "0.000001",
                    "unit_price": "0.000001",
                },
            ],
        },
        headers=auth,
    )
    assert edited.status_code == 200, edited.text
    body = {"company_id": cid, "expected_version": 1}
    assert client.post(path + "/convert", json=body, headers=auth).status_code == 409
    assert client.get("/api/v1/sales/orders", headers=auth).json() == []
    forbidden_fields: tuple[dict[str, object], ...] = (
        {"customer_party_id": payload["party_id"]},
        {"currency": "USD"},
        {"lines": []},
    )
    for forbidden in forbidden_fields:
        assert (
            client.post(path + "/convert", json={**body, **forbidden}, headers=auth).status_code
            == 422
        )
    result = client.post(path + "/convert", json={**body, "expected_version": 2}, headers=auth)
    assert result.status_code == 201, result.text
    order = result.json()
    assert order["customer_party_id"] == new_customer and order["currency"] == "EUR"
    assert sorted(order["lines"], key=lambda line: line["product_code"]) == sorted(
        edited.json()["lines"], key=lambda line: line["product_code"]
    )


@pytest.mark.parametrize(
    "missing",
    ["corebase.sales.quote.read", "corebase.sales.order.read", "corebase.sales.order.manage"],
)
def test_conversion_requires_each_exact_permission(quote_editor, missing):
    account, client, auth, quote, _ = quote_editor
    cid = company(client, auth)
    permissions = {
        "corebase.sales.quote.read",
        "corebase.sales.order.read",
        "corebase.sales.order.manage",
    } - {missing}
    seed_user(
        account.tenant_id,
        email="converter@example.test",
        password="correct-horse-1",
        display_name="Converter",
        permissions=tuple(permissions),
    )
    client.clear_cookies()
    token = login_token(client, account.slug, "converter@example.test", "correct-horse-1")
    response = client.post(
        f"/api/v1/sales/quotes/{quote['id']}/convert",
        json={"company_id": cid, "expected_version": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_conversion_isolation_and_module_gate(quote_editor):
    _, client, auth, quote, _ = quote_editor
    cid = company(client, auth)
    path = f"/api/v1/sales/quotes/{quote['id']}/convert"
    client.clear_cookies()
    assert client.post(path, json={"company_id": cid, "expected_version": 1}).status_code == 401
    other = provision_account("convert-other")
    token = login_token(client, other.slug, other.admin_email, other.admin_password)
    activate(client, token, "sales")
    other_auth = {"Authorization": f"Bearer {token}"}
    other_cid = company(client, other_auth)
    assert (
        client.post(
            path, json={"company_id": other_cid, "expected_version": 1}, headers=other_auth
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/companies?company_id={cid}", headers=other_auth).json() == []
    client.clear_cookies()
    assert (
        client.post(
            path, json={"company_id": other_cid, "expected_version": 1}, headers=auth
        ).status_code
        == 409
    )
    assert client.get("/api/v1/sales/orders", headers=auth).json() == []
    assert (
        client.post(
            "/api/v1/modules/disable", json={"module": "corebase.sales"}, headers=auth
        ).status_code
        == 200
    )
    assert (
        client.post(path, json={"company_id": cid, "expected_version": 1}, headers=auth).status_code
        == 403
    )


def test_concurrent_conversion_retries_return_one_order(quote_editor):
    account, client, auth, quote, _ = quote_editor
    cid = company(client, auth)
    actor = Actor(type="user", id="conversion-retry-proof")
    policy = PolicyService(
        actor=actor,
        tenant_id=account.tenant_id,
        permissions=frozenset(
            {
                "corebase.sales.quote.read",
                "corebase.sales.order.read",
                "corebase.sales.order.manage",
            }
        ),
    )

    async def convert():
        async with tenant_session(get_settings(), account.tenant_id) as session:
            return await SalesOrderService(session).convert_quote(
                tenant_id=account.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=actor,
                actor_id=actor.id,
                quote_id=UUID(quote["id"]),
                company_id=UUID(cid),
                expected_version=1,
            )

    async def race():
        first, second = await asyncio.gather(convert(), convert())
        assert first[0] == second[0] and sorted([first[1], second[1]]) == [False, True]

    run(race())
    assert len(client.get("/api/v1/sales/orders", headers=auth).json()) == 1


def test_reviewed_conversion_racing_with_edit_has_no_partial_or_unreviewed_order(quote_editor):
    account, client, auth, quote, payload = quote_editor
    cid = company(client, auth)
    actor = Actor(type="user", id="review-race-proof")
    policy = PolicyService(
        actor=actor,
        tenant_id=account.tenant_id,
        permissions=frozenset(
            {
                "corebase.sales.quote.read",
                "corebase.sales.quote.manage",
                "corebase.sales.order.read",
                "corebase.sales.order.manage",
            }
        ),
    )

    async def edit():
        try:
            async with tenant_session(get_settings(), account.tenant_id) as session:
                await SalesQuoteService(session).update_quote(
                    tenant_id=account.tenant_id,
                    policy=policy,
                    audit=AuditService(session),
                    actor=actor,
                    actor_id=actor.id,
                    quote_id=UUID(quote["id"]),
                    expected_version=1,
                    party_id=UUID(payload["party_id"]),
                    currency="USD",
                    lines=[{**payload["lines"][0], "unit_price": "27"}],
                )
            return "edited"
        except QuoteStateError:
            return "conflict"

    async def convert():
        try:
            async with tenant_session(get_settings(), account.tenant_id) as session:
                await SalesOrderService(session).convert_quote(
                    tenant_id=account.tenant_id,
                    policy=policy,
                    audit=AuditService(session),
                    actor=actor,
                    actor_id=actor.id,
                    quote_id=UUID(quote["id"]),
                    company_id=UUID(cid),
                    expected_version=1,
                )
            return "converted"
        except OrderStateError:
            return "conflict"

    async def race():
        return await asyncio.gather(edit(), convert())

    results = run(race())
    current = client.get(f"/api/v1/sales/quotes/{quote['id']}", headers=auth).json()
    orders = client.get("/api/v1/sales/orders", headers=auth).json()
    if results[0] == "edited":
        assert results[1] == "conflict" and current["status"] == "open" and orders == []
    else:
        assert (
            results == ["conflict", "converted"]
            and current["status"] == "converted"
            and len(orders) == 1
        )
