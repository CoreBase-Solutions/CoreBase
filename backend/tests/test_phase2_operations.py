"""Phase 2 real PostgreSQL 16 proofs: Inventory, Purchase, Stock Handoff, RLS, append-only."""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.app.main import create_app
from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache
from corebase.core.db import set_tenant_context
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS
from corebase.modules.sales import SALES_PERMISSIONS

ALL_OPS_MODULES = {
    "sales": SALES_PERMISSIONS,
    "inventory": INVENTORY_PERMISSIONS,
    "purchase": PURCHASE_PERMISSIONS,
}


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login(client: AsyncClient, email: str, password: str, slug: str) -> str:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return str(res.json()["csrf_token"])


@pytest.mark.asyncio
async def test_full_procure_stock_transfer_count_ship_reverse_and_bill_pay(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("ops")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Caspian Distribution MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules=ALL_OPS_MODULES,
    )
    csrf = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    headers = {"X-CSRF-Token": csrf}

    # 1. Setup Vendor, Customer, Product, and 2 Warehouses
    vendor = await api_client.post(
        "/api/v1/parties",
        headers=headers,
        json={"name": "Tech Wholesale", "is_vendor": True},
    )
    customer = await api_client.post(
        "/api/v1/parties",
        headers=headers,
        json={"name": "Baku Office", "is_customer": True},
    )
    prod = await api_client.post(
        "/api/v1/inventory/products",
        headers=headers,
        json={"sku": "LAP-01", "name": "Business Laptop", "unit": "EA"},
    )
    wh_main = await api_client.post(
        "/api/v1/inventory/warehouses",
        headers=headers,
        json={"company_id": str(prov.company.id), "code": "MAIN", "name": "Main Hub"},
    )
    wh_store = await api_client.post(
        "/api/v1/inventory/warehouses",
        headers=headers,
        json={"company_id": str(prov.company.id), "code": "STORE", "name": "Retail Store"},
    )
    assert all(r.status_code == 201 for r in (vendor, customer, prod, wh_main, wh_store))
    vendor_id = vendor.json()["id"]
    customer_id = customer.json()["id"]
    prod_id = prod.json()["id"]
    wh_main_id = wh_main.json()["id"]
    wh_store_id = wh_store.json()["id"]

    # 2. Create, confirm, and receive Purchase Order for 10 laptops
    po = await api_client.post(
        "/api/v1/purchase/orders",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "party_id": vendor_id,
            "currency": "AZN",
            "idempotency_key": "po-1",
            "lines": [
                {
                    "item_code": "LAP-01",
                    "description": "Business Laptop",
                    "unit": "EA",
                    "quantity": "10",
                    "unit_price": "1000.00",
                    "tax_rate": "18",
                }
            ],
        },
    )
    assert po.status_code == 201
    po_id = po.json()["id"]
    assert po.json()["grand_total"] == "11800.000000"

    conf_po = await api_client.post(f"/api/v1/purchase/orders/{po_id}/confirm", headers=headers)
    assert conf_po.status_code == 200
    assert conf_po.json()["order_number"] == "PO-00001"

    rcv_po = await api_client.post(
        f"/api/v1/purchase/orders/{po_id}/receive",
        headers=headers,
        json={"delivery_note": "DN-77"},
    )
    assert rcv_po.status_code == 200
    assert rcv_po.json()["status"] == "received"

    # 3. Connector: Receive PO into Main Warehouse (idempotent retry!)
    h1 = await api_client.post(
        f"/api/v1/purchase/orders/{po_id}/receive-to-inventory",
        headers=headers,
        json={"warehouse_id": wh_main_id},
    )
    h2 = await api_client.post(
        f"/api/v1/purchase/orders/{po_id}/receive-to-inventory",
        headers=headers,
        json={"warehouse_id": wh_main_id},
    )
    assert h1.status_code == 201 and h2.status_code == 201
    assert h1.json()["id"] == h2.json()["id"]
    assert h1.json()["doc_number"] == "RCV-00001"

    # 4. Transfer 4 laptops MAIN -> STORE (MAIN=6, STORE=4)
    trf = await api_client.post(
        "/api/v1/inventory/transfers",
        headers=headers,
        json={
            "from_warehouse_id": wh_main_id,
            "to_warehouse_id": wh_store_id,
            "idempotency_key": "trf-1",
            "lines": [{"product_id": prod_id, "quantity": "4"}],
        },
    )
    assert trf.status_code == 201
    assert trf.json()["doc_number"] == "TRF-00001"
    assert len(trf.json()["entries"]) == 2

    # 5. Physical stock count on STORE: stale movement_count rejected (409), valid adjusts 4 -> 3
    stale_cnt = await api_client.post(
        "/api/v1/inventory/stock-counts",
        headers=headers,
        json={
            "warehouse_id": wh_store_id,
            "product_id": prod_id,
            "counted_quantity": "3",
            "expected_movement_count": 0,
            "reason": "Stale count",
        },
    )
    assert stale_cnt.status_code == 409

    ok_cnt = await api_client.post(
        "/api/v1/inventory/stock-counts",
        headers=headers,
        json={
            "warehouse_id": wh_store_id,
            "product_id": prod_id,
            "counted_quantity": "3",
            "expected_movement_count": 1,
            "reason": "Damaged unit removed",
        },
    )
    assert ok_cnt.status_code == 201
    assert ok_cnt.json()["entries"][0]["quantity_delta"] == "-1.000000"

    # Set reorder point = 5 on STORE -> below_reorder is True
    rp = await api_client.put(
        "/api/v1/inventory/reorder-points",
        headers=headers,
        json={"warehouse_id": wh_store_id, "product_id": prod_id, "min_quantity": "5"},
    )
    assert rp.status_code == 204
    store_bal = await api_client.get(
        "/api/v1/inventory/balances", params={"warehouse_id": wh_store_id}
    )
    assert store_bal.json()["items"][0]["quantity_on_hand"] == "3.000000"
    assert store_bal.json()["items"][0]["below_reorder"] is True

    # 6. Sales Order for 6 laptops -> Confirm -> Ship from MAIN (balances to exact 0!)
    so = await api_client.post(
        "/api/v1/sales/orders",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "party_id": customer_id,
            "currency": "AZN",
            "lines": [
                {
                    "item_code": "LAP-01",
                    "description": "Business Laptop",
                    "unit": "EA",
                    "quantity": "6",
                    "unit_price": "1500.00",
                    "tax_rate": "18",
                }
            ],
        },
    )
    so_id = so.json()["id"]
    await api_client.post(f"/api/v1/sales/orders/{so_id}/confirm", headers=headers)

    s1 = await api_client.post(
        f"/api/v1/sales/orders/{so_id}/ship-from-inventory",
        headers=headers,
        json={"warehouse_id": wh_main_id},
    )
    s2 = await api_client.post(
        f"/api/v1/sales/orders/{so_id}/ship-from-inventory",
        headers=headers,
        json={"warehouse_id": wh_main_id},
    )
    assert s1.status_code == 201 and s2.status_code == 201
    assert s1.json()["id"] == s2.json()["id"]
    shp_doc_id = s1.json()["id"]
    ledger_id = s1.json()["entries"][0]["id"]

    main_bal = await api_client.get(
        "/api/v1/inventory/balances", params={"warehouse_id": wh_main_id}
    )
    assert main_bal.json()["items"][0]["quantity_on_hand"] == "0.000000"

    # Shortage guard: shipping 1 more from empty MAIN fails with 409
    shortage = await api_client.post(
        "/api/v1/inventory/shipments",
        headers=headers,
        json={"warehouse_id": wh_main_id, "lines": [{"product_id": prod_id, "quantity": "1"}]},
    )
    assert shortage.status_code == 409

    # Reversing shipment restores MAIN to 6.000000 (idempotent on repeat!)
    rev1 = await api_client.post(
        f"/api/v1/inventory/documents/{shp_doc_id}/reverse", headers=headers
    )
    rev2 = await api_client.post(
        f"/api/v1/inventory/documents/{shp_doc_id}/reverse", headers=headers
    )
    assert rev1.status_code == 201 and rev2.status_code == 201
    assert rev1.json()["id"] == rev2.json()["id"]
    main_after = await api_client.get(
        "/api/v1/inventory/balances", params={"warehouse_id": wh_main_id}
    )
    assert main_after.json()["items"][0]["quantity_on_hand"] == "6.000000"

    # 7. Vendor Bill from PO -> Post -> Partial + Final Payment
    bill = await api_client.post(f"/api/v1/purchase/orders/{po_id}/create-bill", headers=headers)
    assert bill.status_code == 201
    bill_id = bill.json()["id"]

    posted = await api_client.post(f"/api/v1/purchase/bills/{bill_id}/post", headers=headers)
    assert posted.status_code == 200
    assert posted.json()["bill_number"] == "BILL-00001"

    pay1 = await api_client.post(
        f"/api/v1/purchase/bills/{bill_id}/payments",
        headers=headers,
        json={
            "payment_date": "2026-11-26",
            "amount": "5000.00",
            "method": "bank_transfer",
            "idempotency_key": "ppay-1",
        },
    )
    assert pay1.status_code == 201
    ppay_id = pay1.json()["id"]

    over = await api_client.post(
        f"/api/v1/purchase/bills/{bill_id}/payments",
        headers=headers,
        json={"payment_date": "2026-11-26", "amount": "7000.00", "method": "bank_transfer"},
    )
    assert over.status_code == 409

    pay2 = await api_client.post(
        f"/api/v1/purchase/bills/{bill_id}/payments",
        headers=headers,
        json={"payment_date": "2026-11-26", "amount": "6800.00", "method": "bank_transfer"},
    )
    assert pay2.status_code == 201
    bills_list = await api_client.get("/api/v1/purchase/bills", params={"status": "paid"})
    assert bills_list.json()["total"] == 1

    # 8. Append-only DB privilege proofs on BOTH inventory_ledger_entries & purchase_payments
    await set_tenant_context(db_session, prov.tenant.id)
    with pytest.raises(ProgrammingError):
        await db_session.execute(
            text("DELETE FROM inventory_ledger_entries WHERE id = :id"),
            {"id": uuid.UUID(ledger_id)},
        )
    await db_session.rollback()

    await set_tenant_context(db_session, prov.tenant.id)
    with pytest.raises(ProgrammingError):
        await db_session.execute(
            text("DELETE FROM purchase_payments WHERE id = :id"),
            {"id": uuid.UUID(ppay_id)},
        )
    await db_session.rollback()


@pytest.mark.asyncio
async def test_phase2_rls_isolation_and_standalone_purchase_deployment(
    db_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slug_a, slug_b = _slug("p2-a"), _slug("p2-b")
    await provision_tenant(
        db_session,
        slug=slug_a,
        tenant_name="Warehouse A",
        admin_email=f"admin@{slug_a}.test",
        admin_password="StrongPassword123!",
        enable_modules={"inventory": INVENTORY_PERMISSIONS},
    )
    await provision_tenant(
        db_session,
        slug=slug_b,
        tenant_name="Warehouse B",
        admin_email=f"admin@{slug_b}.test",
        admin_password="StrongPassword123!",
        enable_modules=ALL_OPS_MODULES,
    )

    csrf_a = await _login(api_client, f"admin@{slug_a}.test", "StrongPassword123!", slug_a)
    prod = await api_client.post(
        "/api/v1/inventory/products",
        headers={"X-CSRF-Token": csrf_a},
        json={"sku": "SECRET-SKU", "name": "Tenant A Item", "unit": "EA"},
    )
    assert prod.status_code == 201

    app_b = create_app()
    async with AsyncClient(transport=ASGITransport(app=app_b), base_url="http://testserver") as cb:
        await _login(cb, f"admin@{slug_b}.test", "StrongPassword123!", slug_b)
        assert (await cb.get("/api/v1/inventory/products")).json()["total"] == 0

    monkeypatch.setenv("COREBASE_MODULES", '["purchase"]')
    clear_settings_cache()
    purchase_only = create_app()
    paths = set(purchase_only.openapi()["paths"].keys())
    assert "/api/v1/purchase/orders" in paths
    assert "/api/v1/inventory/products" not in paths
    assert "/api/v1/purchase/orders/{order_id}/receive-to-inventory" not in paths
