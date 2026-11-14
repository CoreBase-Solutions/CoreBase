"""Entered line order survives persistence, edits, conversion and upgrades."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from corebase_core import get_settings, tenant_session
from pg_test_harness import PG_BIN, run
from pg_test_harness.tests.test_sales_quote_conversion import company
from pg_test_harness.tests.test_sales_quote_editing import quote_editor as quote_editor

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_full_document_order_survives_create_edit_conversion_and_direct_order(quote_editor):
    _, client, auth, _, payload = quote_editor
    lines = [{**payload["lines"][0], "product_code": f"Service-{i:03d}"} for i in range(200)]
    created = client.post("/api/v1/sales/quotes", json={**payload, "lines": lines}, headers=auth)
    assert created.status_code == 201
    quote = created.json()
    path = f"/api/v1/sales/quotes/{quote['id']}"

    def codes(row):
        return [line["product_code"] for line in row["lines"]]

    assert codes(quote) == codes({"lines": lines})
    assert codes(client.get(path, headers=auth).json()) == codes(quote)
    edited_lines = list(reversed(lines))
    edited = client.patch(
        path,
        json={
            **payload,
            "expected_version": 1,
            "lines": edited_lines,
        },
        headers=auth,
    )
    assert edited.status_code == 200
    assert codes(edited.json()) == codes({"lines": edited_lines})
    assert codes(client.get(path, headers=auth).json()) == codes(edited.json())
    cid = company(client, auth)
    converted = client.post(
        path + "/convert",
        json={
            "company_id": cid,
            "expected_version": 2,
        },
        headers=auth,
    )
    assert converted.status_code == 201
    order = converted.json()
    assert codes(order) == codes(edited.json())
    assert codes(client.get(f"/api/v1/sales/orders/{order['id']}", headers=auth).json()) == codes(
        order
    )
    direct = client.post(
        "/api/v1/sales/orders",
        json={
            "company_id": cid,
            "customer_party_id": payload["party_id"],
            "currency": "USD",
            "lines": lines,
        },
        headers=auth,
    )
    assert direct.status_code == 201
    assert codes(direct.json()) == codes(quote)


def test_positions_are_positive_and_unique_in_both_document_types(quote_editor):
    account, client, auth, quote, _ = quote_editor
    converted = client.post(
        f"/api/v1/sales/quotes/{quote['id']}/convert",
        json={
            "company_id": company(client, auth),
            "expected_version": 1,
        },
        headers=auth,
    )
    assert converted.status_code == 201
    order = converted.json()

    async def verify():
        for table, parent, oid in (
            ("sales_quote_lines", "quote_id", quote["id"]),
            ("sales_order_lines", "order_id", order["id"]),
        ):
            with pytest.raises(IntegrityError):
                async with tenant_session(get_settings(), account.tenant_id) as session:
                    await session.execute(
                        text(f"UPDATE {table} SET position=0 WHERE {parent}=:id"), {"id": oid}
                    )
            with pytest.raises(IntegrityError):
                async with tenant_session(get_settings(), account.tenant_id) as session:
                    await session.execute(
                        text(
                            f"INSERT INTO {table} (id, tenant_id, {parent}, position, "
                            "product_code, unit_of_measure, quantity, unit_price) "
                            "SELECT :new, tenant_id, "
                            f"{parent}, position, product_code, unit_of_measure, "
                            "quantity, unit_price "
                            f"FROM {table} WHERE {parent}=:id LIMIT 1"
                        ),
                        {"id": oid, "new": str(uuid4())},
                    )
            async with tenant_session(get_settings(), account.tenant_id, commit=False) as session:
                assert (
                    await session.execute(
                        text(f"SELECT position FROM {table} WHERE {parent}=:id"), {"id": oid}
                    )
                ).scalar_one() == 1

    run(verify())


def test_upgrade_preserves_previous_read_order_for_every_tenant(pg_cluster, tenant_db):
    from alembic import command

    from pg_test_harness.tests.test_migration_0012_proofs import _alembic_cfg

    dbname = f"line_upgrade_{uuid4().hex}"
    pg_cluster.psql(f"CREATE DATABASE {dbname} OWNER corebase_migrator")
    dsn = tenant_db.migrator_dsn.rsplit("/", 1)[0] + f"/{dbname}"
    cfg = _alembic_cfg(dsn)
    command.upgrade(cfg, "0016_sales_quote_versions")
    documents = []
    for _ in range(2):
        tid, pid, cid, qid, oid = [uuid4() for _ in range(5)]
        pg_cluster.psql(
            f"INSERT INTO tenants (id,name,slug) VALUES ('{tid}','Upgrade','{tid}');"
            "INSERT INTO parties (id,tenant_id,party_kind,org_name) "
            f"VALUES ('{pid}','{tid}','organization','Customer');"
            f"INSERT INTO companies (id,tenant_id,name,currency) "
            f"VALUES ('{cid}','{tid}','Company','USD');"
            "INSERT INTO sales_quotes (id,tenant_id,party_id,currency,status) "
            f"VALUES ('{qid}','{tid}','{pid}','USD','open');"
            "INSERT INTO sales_orders (id,tenant_id,customer_party_id,company_id,currency,status) "
            f"VALUES ('{oid}','{tid}','{pid}','{cid}','USD','open');",
            db=dbname,
        )
        for table, parent, document_id in (
            ("sales_quote_lines", "quote_id", qid),
            ("sales_order_lines", "order_id", oid),
        ):
            documents.append((table, parent, document_id))
            # Equal timestamps exercise the old ID tiebreaker as well.
            for lid, code, date in (
                (UUID(int=3), "Third", "2020-02-01"),
                (UUID(int=2), "Second", "2020-01-01"),
                (UUID(int=1), "First", "2020-01-01"),
            ):
                # Distinct IDs per document, retaining low-byte order.
                lid = UUID(int=(document_id.int & ~255) + lid.int)
                pg_cluster.psql(
                    f"INSERT INTO {table} (id,tenant_id,{parent},product_code,unit_of_measure,"
                    "quantity,unit_price,created_at) "
                    f"VALUES ('{lid}','{tid}','{document_id}','{code}','each',1,10,'{date}');",
                    db=dbname,
                )
    command.upgrade(cfg, "head")
    assert "unversioned=0" in pg_cluster.psql(
        "SELECT 'unversioned=' || count(*) FROM sales_orders WHERE draft_version <> 1", db=dbname
    )
    for table, parent, document_id in documents:
        result = pg_cluster.psql(
            f"SELECT string_agg(product_code, '|' ORDER BY position) FROM {table} "
            f"WHERE {parent}='{document_id}'",
            db=dbname,
        )
        assert "First|Second|Third" in result
        assert "3" in pg_cluster.psql(
            f"SELECT sum(quantity * unit_price) / 10 FROM {table} WHERE {parent}='{document_id}'",
            db=dbname,
        )
