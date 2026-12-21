"""Faza 3 tests: HR Core, 2026-2028 Effective-Dated AZ Payroll, Auto-GL, EMAS & Payslip PDF."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import provision_tenant
from corebase.core.middleware import login_rate_limiter
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS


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
async def test_faza3_effective_dated_az_payroll_2026_2027_2028_and_autogl(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("f3-hr")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Faza3 HR Payroll MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules={"accounting": ACCOUNTING_PERMISSIONS},
    )
    hdrs = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    cid = str(prov.company.id)

    # 1. Verify effective-dated 2026 (3%) -> 2027 (5%) -> 2028 (7%) on 2,000 AZN private non-oil
    for yr, expected_tax in ((2026, Decimal("54")), (2027, Decimal("90")), (2028, Decimal("126"))):
        p_res = await api_client.post(
            "/api/v1/localization/AZ/payroll-preview",
            headers=hdrs,
            json={"gross_salary": "2000", "tax_year": yr, "sector": "private_non_oil"},
        )
        assert p_res.status_code == 200, p_res.text
        assert Decimal(p_res.json()["income_tax"]) == expected_tax
        # DSMF emp on 2000: 6 + 10%*(1800) = 186; ITS emp: 40; ISI emp: 10
        assert Decimal(p_res.json()["dsmf_employee"]) == Decimal("186")
        assert Decimal(p_res.json()["its_employee"]) == Decimal("40")
        assert Decimal(p_res.json()["isi_employee"]) == Decimal("10")

    # Verify > 8,000 AZN bracket (10,000 AZN in 2026):
    # Tax: 625 + 14%*2000 = 905; DSMF emp: 786 + 200 = 986; DSMF er: 1214 + 220 = 1434
    # ITS emp: 160 + 0.5%*2000 = 170; ISI emp: 50
    hi_res = await api_client.post(
        "/api/v1/localization/AZ/payroll-preview",
        headers=hdrs,
        json={"gross_salary": "10000", "tax_year": 2026, "sector": "private_non_oil"},
    )
    assert hi_res.status_code == 200
    assert Decimal(hi_res.json()["income_tax"]) == Decimal("905")
    assert Decimal(hi_res.json()["dsmf_employee"]) == Decimal("986")
    assert Decimal(hi_res.json()["dsmf_employer"]) == Decimal("1434")
    assert Decimal(hi_res.json()["its_employee"]) == Decimal("170")

    # Verify AZ Production Calendar (March 2026 includes Novruz & March 8 holidays)
    cal = await api_client.get("/api/v1/localization/AZ/production-calendar?year=2026&month=3")
    assert cal.status_code == 200
    assert "2026-03-20" in cal.json()["holidays"]

    # 2. Setup Accounting (AZ CoA + Period + Journal + Auto-GL enabled)
    await api_client.patch(
        f"/api/v1/companies/{cid}",
        headers=hdrs,
        json={"require_four_eyes": False, "version": prov.company.version},
    )
    await api_client.post(f"/api/v1/accounting/companies/{cid}/seed-coa", headers=hdrs)
    await api_client.post(
        "/api/v1/accounting/journals",
        headers=hdrs,
        json={"company_id": cid, "code": "GEN", "name": "General", "journal_type": "general"},
    )
    await api_client.post(
        f"/api/v1/accounting/defaults/auto-configure?company_id={cid}&auto_post_enabled=true&auto_post_mode=posted",
        headers=hdrs,
    )
    await api_client.post(
        "/api/v1/accounting/periods",
        headers=hdrs,
        json={
            "company_id": cid,
            "code": "FY-2026",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        },
    )

    # 3. Create Department, Position (FTE 1.00), Employee & Timesheet
    dept = await api_client.post(
        "/api/v1/hr/departments",
        headers=hdrs,
        json={"company_id": cid, "code": "ENG", "name": "Engineering"},
    )
    assert dept.status_code == 201
    pos = await api_client.post(
        "/api/v1/hr/positions",
        headers=hdrs,
        json={
            "company_id": cid,
            "department_id": dept.json()["id"],
            "code": "DEV-SR",
            "title": "Senior Engineer",
            "fte_units": "1.00",
            "base_salary": "2000",
        },
    )
    assert pos.status_code == 201

    emp = await api_client.post(
        "/api/v1/hr/employees",
        headers=hdrs,
        json={
            "company_id": cid,
            "department_id": dept.json()["id"],
            "position_id": pos.json()["id"],
            "employee_code": "EMP-001",
            "full_name": "Leyla Mammadova",
            "fin_code": "5AB1234",
            "bank_iban": "AZ21AIIB38010019449999888877",
            "sector": "private_non_oil",
            "gross_salary": "2000",
            "hire_date": "2026-01-05",
        },
    )
    assert emp.status_code == 201, emp.text
    emp_id = emp.json()["id"]

    ts = await api_client.put(
        "/api/v1/hr/timesheets",
        headers=hdrs,
        json={
            "company_id": cid,
            "employee_id": emp_id,
            "year": 2026,
            "month": 5,
            "work_days_norm": 20,
            "worked_days": 20,
            "bonus_amount": "0",
        },
    )
    assert ts.status_code == 200

    # 4. EMAS contract payload & Hire Order PDF
    emas = await api_client.get(f"/api/v1/hr/employees/{emp_id}/emas-payload")
    assert emas.status_code == 200
    assert emas.json()["employer"]["dsmf_sector_code"] == "6.1.1"
    assert emas.json()["employee"]["fin_code"] == "5AB1234"

    order_pdf = await api_client.get(f"/api/v1/hr/employees/{emp_id}/order.pdf?order_kind=hire")
    assert order_pdf.status_code == 200
    assert order_pdf.content.startswith(b"%PDF-1.4")

    # 5. Calculate & Approve Payroll Run -> Auto-GL posts 721 -> 533/521/522!
    calc_run = await api_client.post(
        "/api/v1/hr/payroll-runs/calculate",
        headers=hdrs,
        json={
            "company_id": cid,
            "year": 2026,
            "month": 5,
            "pay_date": date(2026, 5, 31).isoformat(),
        },
    )
    assert calc_run.status_code == 201, calc_run.text
    run_id = calc_run.json()["id"]
    line_id = calc_run.json()["lines"][0]["id"]
    assert Decimal(calc_run.json()["total_income_tax"]) == Decimal("54")
    assert Decimal(calc_run.json()["total_net"]) == Decimal("1710")

    app_run = await api_client.post(f"/api/v1/hr/payroll-runs/{run_id}/approve", headers=hdrs)
    assert app_run.status_code == 200, app_run.text
    assert app_run.json()["status"] == "approved"

    # Confirm Auto-GL posted balanced payroll accrual to General Ledger (721, 533, 521, 522)
    gl = await api_client.get(
        f"/api/v1/accounting/general-ledger?company_id={cid}&date_from=2026-05-01&date_to=2026-05-31"
    )
    assert gl.status_code == 200
    codes = {r["code"] for r in gl.json()["rows"]}
    assert {"721", "533", "521", "522"}.issubset(codes)

    # 6. Unified Declaration XLSX, Bank Salary Registry CSV & Payslip PDF
    vb = await api_client.get(f"/api/v1/hr/payroll-runs/{run_id}/unified-declaration.xlsx")
    assert vb.status_code == 200
    assert vb.content[:2] == b"PK"

    bank_csv = await api_client.get(f"/api/v1/hr/payroll-runs/{run_id}/bank-registry.csv")
    assert bank_csv.status_code == 200
    assert "AZ21AIIB38010019449999888877" in bank_csv.text

    slip = await api_client.get(f"/api/v1/hr/payroll-lines/{line_id}/payslip.pdf")
    assert slip.status_code == 200
    assert slip.content.startswith(b"%PDF-1.4")
