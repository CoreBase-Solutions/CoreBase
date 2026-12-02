"""Phase 6 proofs: attachments (RLS), bulk imports, E-qaimə/contract refs, bank match, CBAR XML."""

from __future__ import annotations

import io
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.app.main import create_app
from corebase.connectors.banking_fx import parse_cbar_xml
from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache
from corebase.core.middleware import login_rate_limiter
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login(client: AsyncClient, email: str, password: str, slug: str) -> str:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return str(res.json()["csrf_token"])


def test_cbar_xml_parser_computes_exact_rates() -> None:
    sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <ValCurs Date="30.11.2026" Name="AZN resmi mezenneleri">
        <ValType Type="Bank metalları">
            <Valute Code="XAU"><Nominal>1</Nominal><Name>Gold</Name><Value>4500.00</Value></Valute>
        </ValType>
        <ValType Type="Xarici valyutalar">
            <Valute Code="USD"><Nominal>1</Nominal><Name>USD</Name><Value>1.7000</Value></Valute>
            <Valute Code="EUR"><Nominal>1</Nominal><Name>EUR</Name><Value>1.8450</Value></Valute>
            <Valute Code="JPY"><Nominal>100</Nominal><Name>JPY</Name><Value>1.1200</Value></Valute>
        </ValType>
    </ValCurs>"""  # noqa: RUF001
    parsed = parse_cbar_xml(sample_xml)
    assert parsed.as_of == date(2026, 11, 30)
    by_code = {r.code: r for r in parsed.rates}
    assert set(by_code.keys()) == {"USD", "EUR", "JPY"}
    assert by_code["USD"].rate_per_unit == Decimal("1.700000")
    assert by_code["JPY"].nominal == 100
    assert by_code["JPY"].rate_per_unit == Decimal("0.011200")


@pytest.mark.asyncio
async def test_attachments_upload_download_delete_and_tenant_isolation(
    db_session: AsyncSession,
    api_client: AsyncClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    login_rate_limiter.reset()
    monkeypatch.setenv("COREBASE_STORAGE_LOCAL_ROOT", str(tmp_path))
    clear_settings_cache()

    slug_a, slug_b = _slug("atta"), _slug("attb")
    prov_a = await provision_tenant(
        db_session,
        slug=slug_a,
        tenant_name="Tenant A",
        admin_email=f"a@{slug_a}.az",
        admin_password="StrongPassword123!",
        enable_modules={"invoicing": INVOICING_PERMISSIONS},
    )
    await provision_tenant(
        db_session,
        slug=slug_b,
        tenant_name="Tenant B",
        admin_email=f"b@{slug_b}.az",
        admin_password="StrongPassword123!",
        enable_modules={"invoicing": INVOICING_PERMISSIONS},
    )

    csrf_a = await _login(api_client, f"a@{slug_a}.az", "StrongPassword123!", slug_a)
    pdf_bytes = b"%PDF-1.4\nSample signed e-Qaime document\n%%EOF"
    up = await api_client.post(
        "/api/v1/attachments",
        headers={"X-CSRF-Token": csrf_a},
        data={"resource_type": "company", "resource_id": str(prov_a.company.id)},
        files={"file": ("eqaime_2026.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    att_id = up.json()["id"]
    assert up.json()["size_bytes"] == len(pdf_bytes)

    listed = await api_client.get(
        "/api/v1/attachments",
        params={"resource_type": "company", "resource_id": str(prov_a.company.id)},
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    dl = await api_client.get(f"/api/v1/attachments/{att_id}/download")
    assert dl.status_code == 200
    assert dl.content == pdf_bytes

    # Tenant B cannot see or download Tenant A's attachment under forced RLS
    app_b = create_app()
    async with AsyncClient(transport=ASGITransport(app=app_b), base_url="http://testserver") as cb:
        await _login(cb, f"b@{slug_b}.az", "StrongPassword123!", slug_b)
        cross = await cb.get(f"/api/v1/attachments/{att_id}/download")
        assert cross.status_code == 404

    # Tenant A deletes attachment cleanly
    deleted = await api_client.delete(
        f"/api/v1/attachments/{att_id}", headers={"X-CSRF-Token": csrf_a}
    )
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_bulk_imports_eqaime_ref_and_bank_statement_matching(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    login_rate_limiter.reset()
    slug = _slug("onb")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Baku Ops MMC",
        admin_email=f"admin@{slug}.az",
        admin_password="StrongPassword123!",
        enable_modules={
            "invoicing": INVOICING_PERMISSIONS,
            "inventory": INVENTORY_PERMISSIONS,
        },
    )
    csrf = await _login(api_client, f"admin@{slug}.az", "StrongPassword123!", slug)
    headers = {"X-CSRF-Token": csrf}

    # 1. Import template .xlsx downloads cleanly
    tpl = await api_client.get("/api/v1/imports/templates/parties.xlsx")
    assert tpl.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(tpl.content))
    assert wb.sheetnames == ["Parties"]

    # 2. Bulk Parties CSV dry-run catches missing name, then valid CSV commits cleanly
    bad_csv = b"name,tax_id,is_customer\n,1401111111,true\n"
    dry = await api_client.post(
        "/api/v1/imports/parties?dry_run=true",
        headers=headers,
        files={"file": ("parties.csv", bad_csv, "text/csv")},
    )
    assert dry.status_code == 200
    assert len(dry.json()["errors"]) == 1

    good_csv = (
        b"name;code;tax_id;is_customer;is_vendor\n"
        b"Khazar Retail MMC;C-01;1401112231;true;false\n"
        b"Ganja Supply MMC;V-01;1702223341;false;true\n"
    )
    imp_p = await api_client.post(
        "/api/v1/imports/parties?dry_run=false",
        headers=headers,
        files={"file": ("parties.csv", good_csv, "text/csv")},
    )
    assert imp_p.status_code == 200, imp_p.text
    assert imp_p.json()["created_count"] == 2

    # 3. Bulk Products + Opening Stock import
    wh = await api_client.post(
        "/api/v1/inventory/warehouses",
        headers=headers,
        json={"company_id": str(prov.company.id), "code": "MAIN", "name": "Baku Main"},
    )
    assert wh.status_code == 201

    prod_csv = b"sku,name,unit,is_stockable\nPOS-80,Thermal Roll 80mm,ROLL,true\n"
    imp_prod = await api_client.post(
        "/api/v1/imports/products?dry_run=false",
        headers=headers,
        files={"file": ("products.csv", prod_csv, "text/csv")},
    )
    assert imp_prod.status_code == 200
    assert imp_prod.json()["created_count"] == 1

    stock_csv = b"warehouse_code,sku,quantity\nMAIN,POS-80,75\n"
    imp_st = await api_client.post(
        "/api/v1/imports/opening-stock?dry_run=false",
        headers=headers,
        files={"file": ("stock.csv", stock_csv, "text/csv")},
    )
    assert imp_st.status_code == 200, imp_st.text
    assert imp_st.json()["created_count"] == 1

    bal = await api_client.get("/api/v1/inventory/balances")
    assert bal.json()["items"][0]["quantity_on_hand"] == "75.000000"

    # 4. Issue invoice, record DVX E-qaimə № + contract ref, and match via Bank CSV
    parties = (await api_client.get("/api/v1/parties", params={"is_customer": True})).json()[
        "items"
    ]
    cust_id = parties[0]["id"]
    inv_res = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "party_id": cust_id,
            "currency": "AZN",
            "contract_number": "MUQ-2026-01",
            "lines": [
                {"description": "Supply", "quantity": "1", "unit_price": "450.00", "tax_rate": "0"}
            ],
        },
    )
    inv_id = inv_res.json()["id"]
    await api_client.post(f"/api/v1/invoicing/invoices/{inv_id}/issue", headers=headers)

    ref_upd = await api_client.patch(
        f"/api/v1/invoicing/invoices/{inv_id}/fiscal-ref",
        headers=headers,
        json={"eqaime_number": "EQ-2026-00987", "contract_number": "MUQ-2026-01"},
    )
    assert ref_upd.status_code == 200, ref_upd.text
    assert ref_upd.json()["eqaime_number"] == "EQ-2026-00987"

    bank_csv = (
        "tarix;qarşı_tərəf;təyinat;məbləğ;valyuta\n"  # noqa: RUF001
        "2026-11-30;Khazar Retail MMC;Odenis EQ-2026-00987 uzre;450.00;AZN\n"
        "2026-11-30;Unknown Sender;Random transfer;99.99;AZN\n"
    ).encode()
    match_res = await api_client.post(
        "/api/v1/invoicing/bank-statement-preview",
        headers=headers,
        files={"file": ("kapital.csv", bank_csv, "text/csv")},
    )
    assert match_res.status_code == 200, match_res.text
    matches = match_res.json()
    assert len(matches) == 2
    assert matches[0]["matched_invoice_id"] == inv_id
    assert matches[0]["match_confidence"] == "high"
    assert matches[1]["match_confidence"] == "unmatched"
