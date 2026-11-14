"""Open-quotation edits, optimistic versions and conversion races on real PostgreSQL."""

import asyncio
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import text

from corebase_application import create_application
from corebase_contracts import Actor
from corebase_core import AuditService, PolicyService, get_settings, tenant_session
from corebase_sales.orders import SalesOrderService
from corebase_sales.quotes import QuoteStateError, SalesQuoteService
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


@pytest.fixture
def quote_editor(api_env):
    account = provision_account("quote-edit")
    client = _client(["sales"])
    try:
        token = login_token(client, account.slug, account.admin_email, account.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "sales")
        customer = client.post(
            "/api/v1/foundation/parties",
            json={"party_kind": "organization", "name": "Editing Customer"},
            headers=auth,
        ).json()
        payload = {
            "party_id": customer["id"],
            "currency": "USD",
            "lines": [
                {
                    "product_code": "Original",
                    "unit_of_measure": "each",
                    "quantity": "1",
                    "unit_price": "10",
                }
            ],
        }
        response = client.post("/api/v1/sales/quotes", json=payload, headers=auth)
        assert response.status_code == 201, response.text
        yield account, client, auth, response.json(), payload
    finally:
        client.aclose()


def test_quotation_create_retry_recovers_one_document(quote_editor):
    account, client, auth, _, payload = quote_editor
    path = "/api/v1/sales/quotes"
    headers = {**auth, "Idempotency-Key": str(uuid4())}

    async def submit_twice():
        transport = httpx.ASGITransport(app=create_application(["sales"]))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as editor:
            first, second = await asyncio.gather(
                editor.post(path, json=payload, headers=headers),
                editor.post(path, json=payload, headers=headers),
            )
        assert first.status_code == second.status_code == 201, (first.text, second.text)
        assert first.json() == second.json()
        return first.json()

    saved = run(submit_twice())
    equivalent = {
        **payload,
        "currency": "usd",
        "lines": [{**payload["lines"][0], "quantity": "1.0"}],
    }
    assert client.post(path, json=equivalent, headers=headers).json() == saved
    different = client.post(path, json={**payload, "currency": "EUR"}, headers=headers)
    assert different.status_code == 409, different.text
    assert client.get(path, headers=auth).json()[-1]["id"] == saved["id"]
    assert len(client.get(path, headers=auth).json()) == 2

    edited = client.patch(
        f"{path}/{saved['id']}",
        json={**payload, "currency": "EUR", "expected_version": 1},
        headers=auth,
    )
    assert edited.status_code == 200, edited.text
    retry = client.post(path, json=payload, headers=headers)
    assert retry.status_code == 409, retry.text
    assert "was saved and has since changed" in retry.json()["detail"]
    assert len(client.get(path, headers=auth).json()) == 2

    async def verify():
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            audit = await session.scalar(
                text(
                    "SELECT count(*) FROM audit_log "
                    "WHERE action = 'corebase.sales.quote_created' AND resource_id = :qid"
                ),
                {"qid": saved["id"]},
            )
            events = await session.scalar(
                text(
                    "SELECT count(*) FROM event_outbox "
                    "WHERE name = 'sales.quote.created' AND payload->>'quote_id' = :qid"
                ),
                {"qid": saved["id"]},
            )
            assert audit == events == 1

    run(verify())


def test_edit_is_atomic_versioned_audited_and_stale_writes_are_rejected(quote_editor):
    account, client, auth, quote, payload = quote_editor
    path = f"/api/v1/sales/quotes/{quote['id']}"
    assert quote["version"] == 1
    body = {
        **payload,
        "expected_version": 1,
        "currency": "EUR",
        "lines": [
            {
                "product_code": "Edited",
                "unit_of_measure": "hour",
                "quantity": "0.1",
                "unit_price": "0.2",
            },
            {
                "product_code": "Tiny",
                "unit_of_measure": "each",
                "quantity": "0.000001",
                "unit_price": "0.000001",
            },
        ],
    }
    saved = client.patch(path, json=body, headers=auth)
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 2
    assert saved.json()["currency"] == "EUR"
    assert {line["product_code"] for line in saved.json()["lines"]} == {"Edited", "Tiny"}
    assert client.get(path, headers=auth).json() == saved.json()
    assert client.patch(path, json=body, headers=auth).status_code == 409
    assert client.get(path, headers=auth).json() == saved.json()
    invalid = {**body, "expected_version": 2, "lines": [{**body["lines"][0], "quantity": "0"}]}
    assert client.patch(path, json=invalid, headers=auth).status_code == 422
    assert client.get(path, headers=auth).json() == saved.json()
    missing = {key: value for key, value in body.items() if key != "expected_version"}
    assert client.patch(path, json=missing, headers=auth).status_code == 422

    async def verify():
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            audit = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM audit_log "
                        "WHERE action = 'corebase.sales.quote_updated' "
                        "AND resource_id = :qid"
                    ),
                    {"qid": quote["id"]},
                )
            ).scalar_one()
            events = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM event_outbox WHERE name = 'sales.quote.updated' "
                        "AND payload->>'quote_id' = :qid"
                    ),
                    {"qid": quote["id"]},
                )
            ).scalar_one()
            assert audit == events == 1

    run(verify())


def test_edit_permissions_isolation_and_converted_immutability(quote_editor):
    account, client, auth, quote, payload = quote_editor
    path = f"/api/v1/sales/quotes/{quote['id']}"
    body = {**payload, "expected_version": 1}
    assert client.patch(path, json=body, headers=auth).status_code == 200
    client.clear_cookies()
    assert client.patch(path, json=body).status_code == 401
    seed_user(
        account.tenant_id,
        email="editor-reader@example.test",
        password="correct-horse-1",
        display_name="Reader",
        permissions=("corebase.sales.quote.read",),
    )
    reader = login_token(client, account.slug, "editor-reader@example.test", "correct-horse-1")
    assert (
        client.patch(path, json=body, headers={"Authorization": f"Bearer {reader}"}).status_code
        == 403
    )
    client.clear_cookies()
    other = provision_account("quote-edit-other")
    token = login_token(client, other.slug, other.admin_email, other.admin_password)
    activate(client, token, "sales")
    assert (
        client.patch(path, json=body, headers={"Authorization": f"Bearer {token}"}).status_code
        == 404
    )
    client.clear_cookies()
    company = client.post(
        "/api/v1/companies", json={"name": "Editing Company"}, headers=auth
    ).json()
    converted = client.post(
        "/api/v1/sales/orders",
        json={
            "customer_party_id": payload["party_id"],
            "company_id": company["id"],
            "currency": "USD",
            "quote_id": quote["id"],
        },
        headers=auth,
    )
    assert converted.status_code == 201, converted.text
    current = client.get(path, headers=auth).json()
    assert current["status"] == "converted" and current["version"] == 3
    assert client.patch(path, json={**body, "expected_version": 3}, headers=auth).status_code == 409
    assert client.get(path, headers=auth).json() == current


def test_two_concurrent_editors_have_one_winner(quote_editor):
    account, client, auth, quote, payload = quote_editor
    actor = Actor(type="user", id="concurrency-proof")
    policy = PolicyService(
        actor=actor,
        tenant_id=account.tenant_id,
        permissions=frozenset({"corebase.sales.quote.manage"}),
    )

    async def edit(name):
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
                    lines=[{**payload["lines"][0], "product_code": name}],
                )
            return "saved"
        except QuoteStateError:
            return "conflict"

    async def race():
        assert sorted(await asyncio.gather(edit("Editor A"), edit("Editor B"))) == [
            "conflict",
            "saved",
        ]

    run(race())
    current = client.get(f"/api/v1/sales/quotes/{quote['id']}", headers=auth).json()
    assert current["version"] == 2 and len(current["lines"]) == 1
    assert current["lines"][0]["product_code"] in {"Editor A", "Editor B"}


def test_edit_and_conversion_cannot_copy_stale_lines(quote_editor):
    account, client, auth, quote, payload = quote_editor
    company = client.post(
        "/api/v1/companies", json={"name": "Concurrent Company"}, headers=auth
    ).json()
    actor = Actor(type="user", id="conversion-proof")
    policy = PolicyService(
        actor=actor,
        tenant_id=account.tenant_id,
        permissions=frozenset(
            {
                "corebase.sales.quote.manage",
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
        except QuoteStateError:
            pass  # Conversion won; editing is correctly forbidden.

    async def convert():
        async with tenant_session(get_settings(), account.tenant_id) as session:
            return await SalesOrderService(session).create_order(
                tenant_id=account.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=actor,
                actor_id=actor.id,
                customer_party_id=UUID(payload["party_id"]),
                company_id=UUID(company["id"]),
                currency="USD",
                quote_id=UUID(quote["id"]),
            )

    async def race():
        _, oid = await asyncio.gather(edit(), convert())
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            saved_quote = await SalesQuoteService(session).get_quote(UUID(quote["id"]))
            saved_order = await SalesOrderService(session).get_order(oid)
            assert saved_quote is not None and saved_order is not None
            assert saved_quote["status"] == "converted"
            assert saved_quote["lines"] == saved_order["lines"]

    run(race())


def test_migration_preserves_existing_quotations(pg_cluster, tenant_db):
    from alembic import command

    from pg_test_harness.tests.test_migration_0012_proofs import _alembic_cfg

    dbname = f"quote_upgrade_{uuid4().hex}"
    pg_cluster.psql(f"CREATE DATABASE {dbname} OWNER corebase_migrator")
    dsn = tenant_db.migrator_dsn.rsplit("/", 1)[0] + f"/{dbname}"
    cfg = _alembic_cfg(dsn)
    command.upgrade(cfg, "0015_projects")
    tid, pid, qid, lid = (uuid4() for _ in range(4))
    pg_cluster.psql(
        f"INSERT INTO tenants (id, name, slug) VALUES ('{tid}', 'Upgrade', '{tid}');"
        f"INSERT INTO parties (id, tenant_id, party_kind, org_name) "
        f"VALUES ('{pid}', '{tid}', 'organization', 'Existing customer');"
        f"INSERT INTO sales_quotes (id, tenant_id, party_id, currency, status) "
        f"VALUES ('{qid}', '{tid}', '{pid}', 'USD', 'open');"
        f"INSERT INTO sales_quote_lines "
        f"(id, tenant_id, quote_id, product_code, unit_of_measure, quantity, unit_price) "
        f"VALUES ('{lid}', '{tid}', '{qid}', 'Existing item', 'each', 1, 10);",
        db=dbname,
    )
    command.upgrade(cfg, "head")
    result = pg_cluster.psql(
        f"SELECT version, currency, status FROM sales_quotes WHERE id = '{qid}'", db=dbname
    )
    assert "1 | USD | open" in " ".join(result.split())
    assert "Existing item" in pg_cluster.psql(
        f"SELECT product_code FROM sales_quote_lines WHERE id = '{lid}'", db=dbname
    )
