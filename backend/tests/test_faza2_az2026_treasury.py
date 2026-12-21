"""Faza 2 tests: AZ 2026 tax/e-Qaime, GL/CashFlow/Akt Sverki, Cashbook, Banking, Expenses."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import provision_tenant
from corebase.core.middleware import login_rate_limiter
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login(client: AsyncClient, email: str, password: str, slug: str) -> dict[str, str]:
    login_rate_limiter.reset()
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return {"X-CSRF-Token": str(res.json()["csrf_token"])}


@pytest.mark.asyncio
async def test_faza2_az2026_coa_eqaime_tax_reports_and_art175(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f2-az")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza2 AZ MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "accounting": ACCOUNTING_PERMISSIONS,
            "invoicing": INVOICING_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
        },
    )
    hdrs = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)
    today = datetime.now(UTC).date()

    # 1. VOEN validation + Profit Tax 75% micro relief + WHT calculator
    v_ok = await api_client.post(
        "/api/v1/localization/AZ/voen-validate", headers=hdrs, json={"voen": "1401234561"}
    )
    assert v_ok.status_code == 200
    assert v_ok.json()["is_valid"] is True
    assert v_ok.json()["voen_type"] == "legal"

    v_bad = await api_client.post(
        "/api/v1/localization/AZ/voen-validate", headers=hdrs, json={"voen": "1401234569"}
    )
    assert v_bad.json()["is_valid"] is False

    pt_ok = await api_client.post(
        "/api/v1/localization/AZ/profit-tax-calculate",
        headers=hdrs,
        json={
            "gross_revenue": "150000",
            "deductible_expenses": "100000",
            "non_deductible_expenses": "5000",
            "is_micro_enterprise": True,
            "avg_employees": 4,
            "has_social_insurance_debt": False,
        },
    )
    assert pt_ok.status_code == 200
    assert pt_ok.json()["micro_relief_applied"] is True
    assert Decimal(pt_ok.json()["effective_rate_percent"]) == Decimal("5")
    assert Decimal(pt_ok.json()["tax_payable"]) == Decimal("2500")

    pt_denied = await api_client.post(
        "/api/v1/localization/AZ/profit-tax-calculate",
        headers=hdrs,
        json={
            "gross_revenue": "150000",
            "deductible_expenses": "100000",
            "is_micro_enterprise": True,
            "avg_employees": 2,
            "has_social_insurance_debt": False,
        },
    )
    assert pt_denied.json()["micro_relief_applied"] is False
    assert Decimal(pt_denied.json()["effective_rate_percent"]) == Decimal("20")

    wht_res = await api_client.post(
        "/api/v1/localization/AZ/wht-calculate",
        headers=hdrs,
        json={"gross_amount": "10000", "payment_kind": "dividend", "currency": "AZN"},
    )
    assert wht_res.status_code == 200
    assert Decimal(wht_res.json()["wht_amount"]) == Decimal("500")
    assert Decimal(wht_res.json()["net_payable"]) == Decimal("9500")

    # 2. Seed full 60+ AZ CoA & auto-configure defaults
    seed_res = await api_client.post(f"/api/v1/accounting/companies/{cid}/seed-coa", headers=hdrs)
    assert seed_res.status_code == 201, seed_res.text
    accts_res = await api_client.get(f"/api/v1/accounting/accounts?company_id={cid}")
    assert accts_res.status_code == 200
    assert len(accts_res.json()) >= 55

    # Create journals needed for auto-configure defaults
    for jcode, jname, jtype in (
        ("SALES", "Sales Journal", "sales"),
        ("PURCH", "Purchase Journal", "purchase"),
        ("BANK", "Bank Journal", "bank"),
        ("GEN", "General Journal", "general"),
    ):
        await api_client.post(
            "/api/v1/accounting/journals",
            headers=hdrs,
            json={"company_id": cid, "code": jcode, "name": jname, "journal_type": jtype},
        )

    # Disable four-eyes so Auto-GL can auto-post immediately
    await api_client.patch(
        f"/api/v1/companies/{cid}",
        headers=hdrs,
        json={"require_four_eyes": False, "version": prov.company.version},
    )

    cfg_res = await api_client.post(
        f"/api/v1/accounting/defaults/auto-configure?company_id={cid}&auto_post_enabled=true&auto_post_mode=posted",
        headers=hdrs,
    )
    assert cfg_res.status_code == 200

    # Open fiscal period for today
    p_start = today.replace(day=1)
    p_end = (p_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    per_res = await api_client.post(
        "/api/v1/accounting/periods",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": today.strftime("%Y-%m"),
            "start_date": p_start.isoformat(),
            "end_date": p_end.isoformat(),
        },
    )
    assert per_res.status_code == 201, per_res.text

    # 3. Create customer & issue VAT invoice -> Export e-Qaime XML -> Import into draft PurchaseBill
    cust_res = await api_client.post(
        "/api/v1/parties",
        headers=hdrs,
        json={
            "name": "Baku Tech MMC",
            "tax_id": "1409988771",
            "is_customer": True,
            "is_vendor": True,
        },
    )
    assert cust_res.status_code == 201
    party_id = cust_res.json()["id"]

    inv_res = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=hdrs,
        json={
            "company_id": cid,
            "party_id": party_id,
            "currency": "AZN",
            "eqaime_number": "EQ-2026-0001",
            "lines": [
                {
                    "description": "ERP Implementation",
                    "unit": "EA",
                    "quantity": "1",
                    "unit_price": "150000",
                    "tax_rate": "18",
                }
            ],
        },
    )
    assert inv_res.status_code == 201
    inv_id = inv_res.json()["id"]

    iss_res = await api_client.post(f"/api/v1/invoicing/invoices/{inv_id}/issue", headers=hdrs)
    assert iss_res.status_code == 200

    xml_res = await api_client.get(f"/api/v1/invoicing/invoices/{inv_id}/eqaime.xml")
    assert xml_res.status_code == 200
    assert b"<eqaime" in xml_res.content
    assert b"EQ-2026-0001" in xml_res.content

    # Re-fetch invoice to confirm eqaime_status updated to xml_exported
    inv_after = await api_client.get(f"/api/v1/invoicing/invoices/{inv_id}")
    assert inv_after.json()["eqaime_status"] == "xml_exported"

    # Import that XML as an incoming vendor bill
    imp_res = await api_client.post(
        f"/api/v1/purchase/bills/import-eqaime-xml?company_id={cid}",
        headers=hdrs,
        files={"file": ("vendor_eqaime.xml", xml_res.content, "application/xml")},
    )
    assert imp_res.status_code == 201, imp_res.text
    bill_id = imp_res.json()["id"]
    assert imp_res.json()["eqaime_number"] == "EQ-2026-0001"
    assert Decimal(imp_res.json()["tax_total"]) == Decimal("27000")

    # Post bill & pay with principal + VAT Deposit split -> Art. 175 eligible!
    post_b = await api_client.post(f"/api/v1/purchase/bills/{bill_id}/post", headers=hdrs)
    assert post_b.status_code == 200

    pay_b = await api_client.post(
        f"/api/v1/purchase/bills/{bill_id}/payments",
        headers=hdrs,
        json={
            "payment_date": today.isoformat(),
            "amount": "177000",
            "principal_amount": "150000",
            "vat_deposit_amount": "27000",
            "method": "bank_transfer",
            "reference": "VAT-DEP-01",
        },
    )
    assert pay_b.status_code == 201, pay_b.text
    assert Decimal(pay_b.json()["vat_deposit_amount"]) == Decimal("27000")

    # 4. 200k AZN VAT Threshold monitor (150k standard + 120k POS cashless * 0.5 = 210k -> exceeded)
    thr_res = await api_client.get(
        f"/api/v1/localization/AZ/vat-threshold?company_id={cid}&pos_cashless_turnover_azn=120000"
    )
    assert thr_res.status_code == 200
    assert Decimal(thr_res.json()["effective_turnover_azn"]) == Decimal("210000")
    assert thr_res.json()["alert_level"] == "exceeded_100"

    # 5. Art. 175 VAT summary & Multi-sheet Tax Return XLSX
    art_res = await api_client.get(
        f"/api/v1/localization/AZ/vat-art175-summary?company_id={cid}"
        f"&date_from={p_start.isoformat()}&date_to={p_end.isoformat()}"
    )
    assert art_res.status_code == 200
    assert Decimal(art_res.json()["output_vat_azn"]) == Decimal("27000")
    assert Decimal(art_res.json()["eligible_input_vat_azn"]) == Decimal("27000")
    assert Decimal(art_res.json()["net_vat_payable_azn"]) == Decimal("0")

    xlsx_res = await api_client.get(
        f"/api/v1/localization/AZ/tax-return.xlsx?company_id={cid}"
        f"&date_from={p_start.isoformat()}&date_to={p_end.isoformat()}"
    )
    assert xlsx_res.status_code == 200
    assert xlsx_res.content[:2] == b"PK"

    # 6. Record customer payment & verify General Ledger, IAS 7 Cash Flow & Akt Sverki (JSON + PDF)
    pay_inv = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_id}/payments",
        headers=hdrs,
        json={
            "payment_date": today.isoformat(),
            "amount": "177000",
            "method": "bank_transfer",
            "reference": "CUST-PAY-1",
        },
    )
    assert pay_inv.status_code == 201

    gl_res = await api_client.get(f"/api/v1/accounting/general-ledger?company_id={cid}")
    assert gl_res.status_code == 200
    assert len(gl_res.json()["rows"]) >= 2

    cf_res = await api_client.get(
        f"/api/v1/accounting/cash-flow?company_id={cid}"
        f"&date_from={p_start.isoformat()}&date_to={p_end.isoformat()}"
    )
    assert cf_res.status_code == 200
    assert "net_cash_change" in cf_res.json()

    akt_res = await api_client.get(
        f"/api/v1/accounting/reconciliation-act?company_id={cid}&party_id={party_id}"
    )
    assert akt_res.status_code == 200
    assert len(akt_res.json()["lines"]) >= 1

    akt_pdf = await api_client.get(
        f"/api/v1/accounting/reconciliation-act.pdf?company_id={cid}&party_id={party_id}"
    )
    assert akt_pdf.status_code == 200
    assert akt_pdf.content.startswith(b"%PDF-1.4")


@pytest.mark.asyncio
async def test_faza2_cashbook_persisted_banking_and_expenses(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f2-trs")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza2 Treasury MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={
            "accounting": ACCOUNTING_PERMISSIONS,
            "invoicing": INVOICING_PERMISSIONS,
            "purchase": PURCHASE_PERMISSIONS,
        },
    )
    hdrs = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)
    today = datetime.now(UTC).date()

    # 1. Cashbook: Register + KMO (in) + KMI (out) + cash limit warning + PDF
    reg_res = await api_client.post(
        "/api/v1/cash/registers",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": "KASSA-01",
            "name": "Main AZN Cash Register",
            "currency": "AZN",
            "monthly_cash_limit": "15000",
        },
    )
    assert reg_res.status_code == 201
    reg_id = reg_res.json()["id"]

    kmo_res = await api_client.post(
        "/api/v1/cash/vouchers",
        headers=hdrs,
        json={
            "register_id": reg_id,
            "voucher_type": "in",
            "voucher_date": today.isoformat(),
            "counterparty_name": "Retail Sales",
            "basis": "Daily cash deposit",
            "amount": "20000",
        },
    )
    assert kmo_res.status_code == 201
    assert Decimal(kmo_res.json()["balance_after"]) == Decimal("20000")

    kmi_res = await api_client.post(
        "/api/v1/cash/vouchers",
        headers=hdrs,
        json={
            "register_id": reg_id,
            "voucher_type": "out",
            "voucher_date": today.isoformat(),
            "counterparty_name": "Office Supplier",
            "basis": "Cash payout exceeding 15k limit",
            "amount": "16000",
        },
    )
    assert kmi_res.status_code == 201
    assert Decimal(kmi_res.json()["balance_after"]) == Decimal("4000")
    assert kmi_res.json()["cash_limit_warning"] is not None

    pdf_res = await api_client.get(f"/api/v1/cash/vouchers/{kmi_res.json()['id']}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF-1.4")

    # 2. Persisted Bank-Client: Account -> CSV Import -> Dedup re-import -> 1-Click Reconcile
    ba_res = await api_client.post(
        "/api/v1/banking/accounts",
        headers=hdrs,
        json={
            "company_id": cid,
            "bank_name": "PASHA Bank",
            "iban": "AZ21PASH00000000001234567890",
            "currency": "AZN",
            "opening_balance": "1000",
        },
    )
    assert ba_res.status_code == 201
    ba_id = ba_res.json()["id"]

    # Create an issued invoice for 500 AZN to reconcile
    cust = await api_client.post(
        "/api/v1/parties",
        headers=hdrs,
        json={"name": "Caspian Client", "is_customer": True},
    )
    inv = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=hdrs,
        json={
            "company_id": cid,
            "party_id": cust.json()["id"],
            "currency": "AZN",
            "lines": [
                {"description": "Consulting", "quantity": "1", "unit_price": "500", "tax_rate": "0"}
            ],
        },
    )
    inv_id = inv.json()["id"]
    await api_client.post(f"/api/v1/invoicing/invoices/{inv_id}/issue", headers=hdrs)

    csv_payload = (
        f"date;credit;debit;currency;counterparty;reference\n"
        f"{today.isoformat()};500.00;;AZN;Caspian Client;Payment for Consulting\n"
    ).encode()
    imp1 = await api_client.post(
        f"/api/v1/banking/accounts/{ba_id}/import-csv?bank_format=pasha",
        headers=hdrs,
        files={"file": ("pasha.csv", csv_payload, "text/csv")},
    )
    assert imp1.status_code == 201
    assert imp1.json()["imported_count"] == 1
    assert Decimal(imp1.json()["current_balance"]) == Decimal("1500")

    # Re-importing exact same CSV deduplicates cleanly
    imp2 = await api_client.post(
        f"/api/v1/banking/accounts/{ba_id}/import-csv?bank_format=pasha",
        headers=hdrs,
        files={"file": ("pasha.csv", csv_payload, "text/csv")},
    )
    assert imp2.json()["imported_count"] == 0
    assert imp2.json()["duplicate_skipped_count"] == 1

    txs = await api_client.get(f"/api/v1/banking/transactions?bank_account_id={ba_id}")
    tx_id = txs.json()["items"][0]["id"]

    rec = await api_client.post(
        f"/api/v1/banking/transactions/{tx_id}/reconcile",
        headers=hdrs,
        json={"invoice_id": inv_id},
    )
    assert rec.status_code == 200, rec.text
    assert rec.json()["status"] == "reconciled"
    inv_paid = await api_client.get(f"/api/v1/invoicing/invoices/{inv_id}")
    assert inv_paid.json()["status"] == "paid"

    # 3. Expense Advances & Business Trips (auto Baku 125 AZN/day per-diem + submit/approve/settle)
    exp_res = await api_client.post(
        "/api/v1/expenses/advances",
        headers=hdrs,
        json={
            "company_id": cid,
            "employee_name": "Rashad Aliyev",
            "advance_type": "business_trip",
            "destination": "Baku",
            "trip_days": 3,
            "advance_amount": "500",
            "currency": "AZN",
            "issue_date": today.isoformat(),
        },
    )
    assert exp_res.status_code == 201, exp_res.text
    adv_id = exp_res.json()["id"]
    assert Decimal(exp_res.json()["per_diem_rate"]) == Decimal("125")
    assert Decimal(exp_res.json()["spent_amount"]) == Decimal("375")

    add_it = await api_client.post(
        f"/api/v1/expenses/advances/{adv_id}/items",
        headers=hdrs,
        json={
            "expense_date": today.isoformat(),
            "category": "hotel",
            "description": "Baku Business Hotel",
            "amount": "200",
        },
    )
    assert add_it.status_code == 201
    assert Decimal(add_it.json()["spent_amount"]) == Decimal("575")
    assert Decimal(add_it.json()["balance_due"]) == Decimal("75")

    sub_r = await api_client.post(f"/api/v1/expenses/advances/{adv_id}/submit", headers=hdrs)
    assert sub_r.json()["status"] == "submitted"
    app_r = await api_client.post(f"/api/v1/expenses/advances/{adv_id}/approve", headers=hdrs)
    assert app_r.json()["status"] == "approved"
    set_r = await api_client.post(f"/api/v1/expenses/advances/{adv_id}/settle", headers=hdrs)
    assert set_r.json()["status"] == "settled"
