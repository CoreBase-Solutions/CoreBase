"""Purchase-only workspace, exact totals, discovery and ordered-line upgrade."""

from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from corebase_business_foundation import NumberingService
from corebase_core import get_settings, tenant_session
from corebase_purchase.orders import po_total_exact
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


@pytest.fixture
def purchase_workspace(api_env):
    account = provision_account("purchase-workspace")
    client = _client(["purchase"])
    try:
        token = login_token(client, account.slug, account.admin_email, account.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "purchase")
        supplier = client.post(
            "/api/v1/purchase/vendors", json={"org_name": "Sample supplier"}, headers=auth
        ).json()
        company = client.post(
            "/api/v1/companies", json={"name": "Main company"}, headers=auth
        ).json()
        payload = {
            "vendor_party_id": supplier["party_id"],
            "company_id": company["id"],
            "currency": "USD",
            "lines": [
                {
                    "product_code": "First service",
                    "unit_of_measure": "each",
                    "quantity": "0.1",
                    "unit_price": "0.2",
                },
                {
                    "product_code": "Tiny item",
                    "unit_of_measure": "each",
                    "quantity": "0.000001",
                    "unit_price": "0.000001",
                },
            ],
        }
        yield account, client, auth, supplier, company, payload
    finally:
        client.aclose()


def test_standalone_order_reopens_exactly_and_is_audited_once(purchase_workspace):
    account, client, auth, _, _, payload = purchase_workspace
    response = client.post("/api/v1/purchase/orders", json=payload, headers=auth)
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["status"] == "open" and row["po_number"] is None and row["rfq_id"] is None
    assert [line["product_code"] for line in row["lines"]] == ["First service", "Tiny item"]
    assert po_total_exact(row["lines"]) == Decimal("0.020000000001")
    assert client.get(f"/api/v1/purchase/orders/{row['id']}", headers=auth).json() == row
    assert client.get("/api/v1/sales/orders", headers=auth).status_code == 404
    assert client.get("/api/v1/inventory/warehouses", headers=auth).status_code == 404
    bad = {**payload, "lines": [{**payload["lines"][0], "quantity": "0"}]}
    assert client.post("/api/v1/purchase/orders", json=bad, headers=auth).status_code == 422
    assert (
        client.post(
            "/api/v1/purchase/orders", json={**payload, "tenant_id": str(uuid4())}, headers=auth
        ).status_code
        == 422
    )

    async def verify():
        async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
            audit = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM audit_log "
                        "WHERE action='corebase.purchase.order_created' "
                        "AND resource_id=:id"
                    ),
                    {"id": row["id"]},
                )
            ).scalar_one()
            event = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM event_outbox WHERE name='purchase.order.created' "
                        "AND payload->>'order_id'=:id"
                    ),
                    {"id": row["id"]},
                )
            ).scalar_one()
            assert audit == event == 1

    run(verify())


def test_supplier_discovery_is_literal_bounded_and_excludes_inactive_parties(purchase_workspace):
    _, client, auth, supplier, _, payload = purchase_workspace
    saved = []
    for index, name in enumerate(["Match A", "match B", "Literal%_\\supplier", "Supplier's"]):
        result = client.post(
            "/api/v1/purchase/vendors",
            json={"org_name": name, "vendor_code": f"Code-{index}"},
            headers=auth,
        )
        assert result.status_code == 201
        saved.append(result.json())

    def find(**params):
        result = client.get("/api/v1/purchase/vendors", params=params, headers=auth)
        assert result.status_code == 200, result.text
        return [row["id"] for row in result.json()]

    assert find(q="MATCH", active=True, limit=1, offset=1) == [saved[1]["id"]]
    for literal in ("%", "_", "\\"):
        assert find(q=literal) == [saved[2]["id"]]
    assert find(q="' OR TRUE --") == []
    assert find(q="Code-3") == [saved[3]["id"]]
    assert find(q="'") == [saved[3]["id"]]
    assert find(party_id=supplier["party_id"], limit=1) == [supplier["id"]]
    assert (
        client.post(
            f"/api/v1/foundation/parties/{supplier['party_id']}/deactivate", headers=auth
        ).status_code
        == 204
    )
    assert supplier["id"] not in find(active=True)
    assert supplier["id"] in find(active=False)
    assert find(party_id=supplier["party_id"]) == [
        supplier["id"]
    ]  # Historical identity remains readable.
    assert client.post("/api/v1/purchase/orders", json=payload, headers=auth).status_code == 409
    assert (
        client.post(
            "/api/v1/purchase/rfqs",
            json={"vendor_party_id": supplier["party_id"], "currency": "USD", "lines": []},
            headers=auth,
        ).status_code
        == 409
    )
    assert (
        client.get("/api/v1/purchase/vendors", params={"q": "x" * 201}, headers=auth).status_code
        == 422
    )
    assert client.get("/api/v1/purchase/vendors?party_id=invalid", headers=auth).status_code == 422


def test_exact_read_write_permissions_tenant_company_and_module_gates(purchase_workspace):
    account, client, auth, supplier, _, payload = purchase_workspace
    row = client.post("/api/v1/purchase/orders", json=payload, headers=auth).json()
    seed_user(
        account.tenant_id,
        email="purchase-reader@example.test",
        password="correct-horse-1",
        display_name="Reader",
        permissions=("corebase.purchase.order.read",),
    )
    token = login_token(client, account.slug, "purchase-reader@example.test", "correct-horse-1")
    reader = {"Authorization": f"Bearer {token}"}
    path = f"/api/v1/purchase/orders/{row['id']}"
    assert client.get(path, headers=reader).status_code == 200
    assert client.get("/api/v1/purchase/orders?q=First", headers=reader).status_code == 200
    assert client.post("/api/v1/purchase/orders", json=payload, headers=reader).status_code == 403
    assert (
        client.get(
            f"/api/v1/purchase/vendors?party_id={supplier['party_id']}", headers=reader
        ).status_code
        == 403
    )
    other = provision_account("purchase-other")
    token = login_token(client, other.slug, other.admin_email, other.admin_password)
    activate(client, token, "purchase")
    other_auth = {"Authorization": f"Bearer {token}"}
    assert client.get(path, headers=other_auth).status_code == 404
    assert client.get("/api/v1/purchase/orders?q=First", headers=other_auth).json() == []
    assert (
        client.get(
            f"/api/v1/purchase/vendors?party_id={supplier['party_id']}", headers=other_auth
        ).json()
        == []
    )
    foreign = client.post(
        "/api/v1/companies", json={"name": "Other company"}, headers=other_auth
    ).json()
    assert (
        client.post(
            "/api/v1/purchase/orders", json={**payload, "company_id": foreign["id"]}, headers=auth
        ).status_code
        == 409
    )
    client.clear_cookies()
    assert client.get(path).status_code == 401
    assert (
        client.post(
            "/api/v1/modules/disable", json={"module": "corebase.purchase"}, headers=auth
        ).status_code
        == 200
    )
    assert client.get(path, headers=auth).status_code == 403


def test_order_filters_run_before_pagination_and_match_numbers_literally(purchase_workspace):
    account, client, auth, _, company, payload = purchase_workspace
    ids = []
    for code in ["Match first", "MATCH second", "Literal%_"]:
        response = client.post(
            "/api/v1/purchase/orders",
            json={**payload, "lines": [{**payload["lines"][0], "product_code": code}]},
            headers=auth,
        )
        assert response.status_code == 201
        ids.append(response.json()["id"])

    def find(**params):
        result = client.get("/api/v1/purchase/orders", params=params, headers=auth)
        assert result.status_code == 200
        return [row["id"] for row in result.json()]

    assert find(q="match", status="open", limit=1, offset=1) == [ids[1]]
    assert find(q="%") == [ids[2]]
    assert find(q=ids[0][:8]) == [ids[0]]
    assert (
        client.post(f"/api/v1/purchase/orders/{ids[1]}/cancel", json={}, headers=auth).status_code
        == 204
    )
    assert find(q="match", status="cancelled") == [ids[1]]

    async def numbering():
        async with tenant_session(get_settings(), account.tenant_id) as session:
            await NumberingService(session).ensure_series(
                tenant_id=account.tenant_id,
                company_id=UUID(company["id"]),
                doc_type="PO",
                prefix="PO",
            )

    run(numbering())
    assert (
        client.post(
            f"/api/v1/purchase/orders/{ids[0]}/confirm",
            json={"company_id": company["id"]},
            headers=auth,
        ).status_code
        == 200
    )
    assert find(q="po-00000001", status="confirmed") == [ids[0]]
    assert find(q="'") == []
    assert client.get("/api/v1/purchase/orders?status=delivered", headers=auth).status_code == 422
    assert (
        client.get("/api/v1/purchase/orders", params={"q": "x" * 201}, headers=auth).status_code
        == 422
    )


def test_two_hundred_items_keep_order_for_direct_and_awarded_orders(purchase_workspace):
    _, client, auth, supplier, company, payload = purchase_workspace
    lines = [{**payload["lines"][0], "product_code": f"Item-{i:03d}"} for i in range(200)]
    expected = [line["product_code"] for line in lines]
    direct = client.post("/api/v1/purchase/orders", json={**payload, "lines": lines}, headers=auth)
    assert direct.status_code == 201
    assert [line["product_code"] for line in direct.json()["lines"]] == expected
    rfq = client.post(
        "/api/v1/purchase/rfqs",
        json={"vendor_party_id": supplier["party_id"], "currency": "USD", "lines": lines},
        headers=auth,
    )
    assert rfq.status_code == 201
    assert [line["product_code"] for line in rfq.json()["lines"]] == expected
    assert (
        client.post(
            f"/api/v1/purchase/rfqs/{rfq.json()['id']}/send", json={}, headers=auth
        ).status_code
        == 204
    )
    awarded = client.post(
        "/api/v1/purchase/orders",
        json={
            "vendor_party_id": supplier["party_id"],
            "company_id": company["id"],
            "currency": "USD",
            "rfq_id": rfq.json()["id"],
        },
        headers=auth,
    )
    assert awarded.status_code == 201
    saved = client.get(f"/api/v1/purchase/orders/{awarded.json()['id']}", headers=auth).json()
    assert [line["product_code"] for line in saved["lines"]] == expected


def test_rfq_award_uses_quoted_prices_and_the_saved_request(purchase_workspace):
    tenant, client, auth, supplier, company, payload = purchase_workspace
    lines = [{**payload["lines"][0], "unit_price": None}, payload["lines"][1]]
    created = client.post(
        "/api/v1/purchase/rfqs",
        json={"vendor_party_id": supplier["party_id"], "currency": "USD", "lines": lines},
        headers=auth,
    )
    assert created.status_code == 201, created.text
    rfq = created.json()
    base = f"/api/v1/purchase/rfqs/{rfq['id']}"
    assert client.post(f"{base}/send", json={}, headers=auth).status_code == 204
    path = f"{base}/award"
    body = {"company_id": company["id"], "prices": ["99999999999999.000001", "0.000002"]}
    assert client.post(path, json={**body, "prices": ["1"]}, headers=auth).status_code == 409
    for invalid in ({"prices": ["NaN", "1"]}, {"prices": [0.1, "1"]}, {"currency": "EUR"}):
        assert client.post(path, json={**body, **invalid}, headers=auth).status_code == 422

    seed_user(
        tenant.tenant_id,
        email="order-only@example.test",
        password="order-only-password",
        display_name="Order-only operator",
        permissions=("corebase.purchase.order.read", "corebase.purchase.order.manage"),
    )
    token = login_token(client, tenant.slug, "order-only@example.test", "order-only-password")
    assert (
        client.post(path, json=body, headers={"Authorization": f"Bearer {token}"}).status_code
        == 403
    )

    awarded = client.post(path, json=body, headers=auth)
    assert awarded.status_code == 201, awarded.text
    order = awarded.json()
    assert order["vendor_party_id"] == supplier["party_id"] and order["currency"] == "USD"
    assert order["rfq_id"] == rfq["id"] and order["po_number"] is None and order["status"] == "open"
    assert [line["product_code"] for line in order["lines"]] == [
        line["product_code"] for line in lines
    ]
    assert [Decimal(line["unit_price"]) for line in order["lines"]] == [
        Decimal(price) for price in body["prices"]
    ]
    saved = client.get(base, headers=auth).json()
    assert saved["awarded_order_id"] == order["id"] and saved["status"] == "awarded"
    assert saved["lines"] == rfq["lines"]
    assert client.post(path, json=body, headers=auth).status_code == 409
    assert len(client.get("/api/v1/purchase/orders", headers=auth).json()) == 1


def test_line_positions_are_positive_unique_and_transactional(purchase_workspace):
    account, client, auth, supplier, _, payload = purchase_workspace
    order = client.post("/api/v1/purchase/orders", json=payload, headers=auth).json()
    rfq = client.post(
        "/api/v1/purchase/rfqs",
        json={
            "vendor_party_id": supplier["party_id"],
            "currency": "USD",
            "lines": payload["lines"],
        },
        headers=auth,
    ).json()

    async def verify():
        for table, parent, oid in (
            ("purchase_rfq_lines", "rfq_id", rfq["id"]),
            ("purchase_order_lines", "order_id", order["id"]),
        ):
            for position in (0, 1):
                with pytest.raises(IntegrityError):
                    async with tenant_session(get_settings(), account.tenant_id) as session:
                        await session.execute(
                            text(f"UPDATE {table} SET position=:position WHERE {parent}=:id"),
                            {"id": oid, "position": position},
                        )
            async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
                positions = (
                    (
                        await session.execute(
                            text(
                                f"SELECT position FROM {table} WHERE {parent}=:id ORDER BY position"
                            ),
                            {"id": oid},
                        )
                    )
                    .scalars()
                    .all()
                )
                assert positions == [1, 2]

    run(verify())


def test_upgrade_preserves_existing_order_and_data_across_tenants(pg_cluster, tenant_db):
    from alembic import command

    from pg_test_harness.tests.test_migration_0012_proofs import _alembic_cfg

    name = f"purchase_upgrade_{uuid4().hex}"
    pg_cluster.psql(f"CREATE DATABASE {name} OWNER corebase_migrator")
    cfg = _alembic_cfg(tenant_db.migrator_dsn.rsplit("/", 1)[0] + f"/{name}")
    command.upgrade(cfg, "0017_sales_line_positions")
    documents = []
    for _ in range(2):
        tid, pid, cid, rid, oid = [uuid4() for _ in range(5)]
        pg_cluster.psql(
            f"INSERT INTO tenants(id,name,slug) VALUES('{tid}','Upgrade','{tid}');"
            "INSERT INTO parties(id,tenant_id,party_kind,org_name) "
            f"VALUES('{pid}','{tid}','organization','Supplier');"
            "INSERT INTO companies(id,tenant_id,name,currency) "
            f"VALUES('{cid}','{tid}','Company','USD');"
            "INSERT INTO purchase_rfqs(id,tenant_id,vendor_party_id,currency,status) "
            f"VALUES('{rid}','{tid}','{pid}','USD','draft');"
            "INSERT INTO purchase_orders(id,tenant_id,vendor_party_id,company_id,currency,status) "
            f"VALUES('{oid}','{tid}','{pid}','{cid}','USD','open');",
            db=name,
        )
        for table, parent, price, document_id in (
            ("purchase_rfq_lines", "rfq_id", "target_price", rid),
            ("purchase_order_lines", "order_id", "unit_price", oid),
        ):
            documents.append((table, parent, document_id))
            for low, code, date in (
                (3, "Third", "2020-02-01"),
                (2, "Second", "2020-01-01"),
                (1, "First", "2020-01-01"),
            ):
                lid = UUID(int=(document_id.int & ~255) + low)
                pg_cluster.psql(
                    f"INSERT INTO {table}(id,tenant_id,{parent},product_code,unit_of_measure,"
                    f"quantity,{price},created_at) "
                    f"VALUES('{lid}','{tid}','{document_id}','{code}','each',1,10,'{date}');",
                    db=name,
                )
    command.upgrade(cfg, "0020_inventory_stock_counts")
    previous_orders = [oid for table, _, oid in documents if table == "purchase_order_lines"]
    for oid in previous_orders:
        pg_cluster.psql(
            "UPDATE purchase_orders SET status='confirmed', confirmed_at=now(),"
            f" po_number='LEGACY-00000001' WHERE id='{oid}'",
            db=name,
        )
    command.upgrade(cfg, "0021_purchase_order_receipts")
    for oid in previous_orders:
        assert "confirmed|LEGACY-00000001|true" in pg_cluster.psql(
            "SELECT status || '|' || po_number || '|' || (received_at IS NULL)::text"
            f" FROM purchase_orders WHERE id='{oid}'",
            db=name,
        )
    pg_cluster.psql(
        "UPDATE purchase_orders SET received_at=now(), receipt_note='Prior delivery'"
        f" WHERE id='{previous_orders[0]}'",
        db=name,
    )
    command.upgrade(cfg, "head")
    assert "1|Prior delivery" in pg_cluster.psql(
        "SELECT draft_version::text || '|' || receipt_note FROM purchase_orders"
        f" WHERE id='{previous_orders[0]}'",
        db=name,
    )
    for table, parent, oid in documents:
        assert "First|Second|Third" in pg_cluster.psql(
            f"SELECT string_agg(product_code,'|' ORDER BY position) FROM {table} "
            f"WHERE {parent}='{oid}'",
            db=name,
        )
        assert "3" in pg_cluster.psql(
            f"SELECT sum(quantity) FROM {table} WHERE {parent}='{oid}'", db=name
        )
