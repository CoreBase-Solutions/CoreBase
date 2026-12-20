"""Phase 7 proofs: Education module (Study Abroad + Academy), Profile Fit, Billing & RLS."""

from __future__ import annotations

import io
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import provision_tenant
from corebase.core.config import clear_settings_cache
from corebase.core.middleware import login_rate_limiter
from corebase.modules.education import EDUCATION_PERMISSIONS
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


@pytest.mark.asyncio
async def test_study_abroad_students_fit_calculator_and_commission_invoicing(
    db_session: AsyncSession,
    api_client: AsyncClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    login_rate_limiter.reset()
    monkeypatch.setenv("COREBASE_STORAGE_LOCAL_ROOT", str(tmp_path))
    clear_settings_cache()

    slug = _slug("eduabroad")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Baku Study Abroad MMC",
        admin_email="counselor@bakuabroad.az",
        admin_password="Password1234!",
        enable_modules={
            "education": EDUCATION_PERMISSIONS,
            "invoicing": INVOICING_PERMISSIONS,
        },
    )
    csrf = await _login(api_client, "counselor@bakuabroad.az", "Password1234!", slug)
    headers = {"X-CSRF-Token": csrf}

    # 1. Create student party and student profile (STU-00001)
    p_res = await api_client.post(
        "/api/v1/parties",
        headers=headers,
        json={
            "name": "Aysel Huseynova",
            "party_type": "person",
            "is_customer": True,
            "email": "aysel@example.az",
        },
    )
    assert p_res.status_code == 201, p_res.text
    party_id = p_res.json()["id"]

    st_res = await api_client.post(
        "/api/v1/education/students",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "party_id": party_id,
            "stage": "counselling",
            "current_school": "Baku European Lyceum",
            "gpa": "92.5",
            "gpa_scale": "100",
            "target_intake": "Fall 2027",
            "preferred_subject": "Computer Engineering",
        },
    )
    assert st_res.status_code == 201, st_res.text
    student = st_res.json()
    assert student["reference"] == "STU-00001"
    student_id = student["id"]

    # Duplicate student profile for same party rejected (409)
    dup_res = await api_client.post(
        "/api/v1/education/students",
        headers=headers,
        json={"company_id": str(prov.company.id), "party_id": party_id},
    )
    assert dup_res.status_code == 409

    # 2. Student document checklist + verification + real attachment upload
    doc_res = await api_client.post(
        f"/api/v1/education/students/{student_id}/documents",
        headers=headers,
        json={"document_type": "passport", "title": "AZ International Passport"},
    )
    assert doc_res.status_code == 201, doc_res.text
    doc_id = doc_res.json()["id"]
    assert doc_res.json()["verified"] is False

    ver_res = await api_client.patch(
        f"/api/v1/education/students/{student_id}/documents/{doc_id}/verify",
        headers=headers,
        json={"verified": True},
    )
    assert ver_res.status_code == 200, ver_res.text
    assert ver_res.json()["verified"] is True
    assert ver_res.json()["verified_at"] is not None

    att_res = await api_client.post(
        "/api/v1/attachments",
        headers=headers,
        data={"resource_type": "student", "resource_id": student_id},
        files={"file": ("passport-scan.pdf", b"%PDF-1.4 fake passport", "application/pdf")},
    )
    assert att_res.status_code == 201, att_res.text
    att_id = att_res.json()["id"]

    # Link uploaded passport PDF directly to the student document vault slot
    link_res = await api_client.patch(
        f"/api/v1/education/students/{student_id}/documents/{doc_id}/attach",
        headers=headers,
        json={"attachment_id": att_id},
    )
    assert link_res.status_code == 200, link_res.text
    assert link_res.json()["attachment_id"] == att_id

    # Populate remaining standard Study Abroad document checklist idempotently (8 standard slots)
    pop_res = await api_client.post(
        f"/api/v1/education/students/{student_id}/documents/populate-checklist",
        headers=headers,
    )
    assert pop_res.status_code == 201, pop_res.text
    assert len(pop_res.json()) == 8

    # 3. Opt-in seed EU sample universities (idempotent)
    seed1 = await api_client.post("/api/v1/education/universities/seed-samples", headers=headers)
    assert seed1.status_code == 201, seed1.text
    assert len(seed1.json()) == 4
    seed2 = await api_client.post("/api/v1/education/universities/seed-samples", headers=headers)
    assert seed2.status_code == 201
    assert len(seed2.json()) == 4

    polito = next(u for u in seed1.json() if "Politecnico" in u["name"])
    progs_res = await api_client.get(
        "/api/v1/education/programs", params={"university_id": polito["id"]}
    )
    assert progs_res.status_code == 200
    polito_prog = progs_res.json()[0]

    # 4. Create application & test transparent Profile Fit Calculator
    app_res = await api_client.post(
        "/api/v1/education/applications",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "student_id": student_id,
            "program_id": polito_prog["id"],
            "service_fee": "1200.00",
            "commission_amount": "850.00",
            "currency": "EUR",
        },
    )
    assert app_res.status_code == 201, app_res.text
    app_data = app_res.json()
    app_id = app_data["id"]

    # Blocked before manual_requirements_confirmed is checked
    blocked = await api_client.post(
        f"/api/v1/education/applications/{app_id}/calculate-fit", headers=headers
    )
    assert blocked.status_code == 409

    # Confirm manual review -> incomplete (no scores yet)
    upd = await api_client.patch(
        f"/api/v1/education/applications/{app_id}",
        headers=headers,
        json={"version": app_data["version"], "manual_requirements_confirmed": True},
    )
    assert upd.status_code == 200
    fit_inc = await api_client.post(
        f"/api/v1/education/applications/{app_id}/calculate-fit", headers=headers
    )
    assert fit_inc.status_code == 200, fit_inc.text
    assert fit_inc.json()["fit_status"] == "incomplete"

    # Add SAT (passing) + IELTS with writing=4.5 (section below 5.0) -> fit_status == 'below'
    future = (date.today() + timedelta(days=365)).isoformat()
    await api_client.post(
        f"/api/v1/education/students/{student_id}/scores",
        headers=headers,
        json={
            "exam_type": "sat",
            "score": "1260",
            "max_score": "1600",
            "reading": "610",
            "math": "650",
            "valid_until": future,
        },
    )
    await api_client.post(
        f"/api/v1/education/students/{student_id}/scores",
        headers=headers,
        json={
            "exam_type": "ielts",
            "score": "6.0",
            "max_score": "9.0",
            "reading": "6.5",
            "listening": "6.5",
            "writing": "4.5",
            "speaking": "6.5",
            "valid_until": future,
        },
    )
    fit_below = await api_client.post(
        f"/api/v1/education/applications/{app_id}/calculate-fit", headers=headers
    )
    assert fit_below.status_code == 200
    assert fit_below.json()["fit_status"] == "below"

    # Add stronger IELTS (all sections >= 5.0) -> fit_status == 'fit'
    await api_client.post(
        f"/api/v1/education/students/{student_id}/scores",
        headers=headers,
        json={
            "exam_type": "ielts",
            "score": "7.0",
            "max_score": "9.0",
            "reading": "7.0",
            "listening": "7.5",
            "writing": "6.5",
            "speaking": "7.0",
            "valid_until": future,
        },
    )
    fit_ok = await api_client.post(
        f"/api/v1/education/applications/{app_id}/calculate-fit", headers=headers
    )
    assert fit_ok.status_code == 200, fit_ok.text
    fit_pct = Decimal(fit_ok.json()["fit_percent"])
    assert fit_ok.json()["fit_status"] == "fit"
    assert Decimal("55") <= fit_pct <= Decimal("90")
    assert "not a statistical admission probability" in (fit_ok.json()["fit_detail"] or "")

    # 5. Create agency service fee invoice + university commission invoice
    svc_inv = await api_client.post(
        f"/api/v1/education/applications/{app_id}/create-invoice",
        headers=headers,
        json={"bill_type": "service_fee"},
    )
    assert svc_inv.status_code == 201, svc_inv.text
    assert Decimal(svc_inv.json()["grand_total"]) == Decimal("1200.00")

    comm_inv = await api_client.post(
        f"/api/v1/education/applications/{app_id}/create-invoice",
        headers=headers,
        json={"bill_type": "commission"},
    )
    assert comm_inv.status_code == 201, comm_inv.text
    assert Decimal(comm_inv.json()["grand_total"]) == Decimal("850.00")

    app_after = await api_client.get(f"/api/v1/education/applications/{app_id}")
    assert app_after.status_code == 200
    assert app_after.json()["commission_status"] == "invoiced"
    assert app_after.json()["invoice_id"] == svc_inv.json()["id"]
    assert app_after.json()["commission_invoice_id"] == comm_inv.json()["id"]


@pytest.mark.asyncio
async def test_academy_courses_cohorts_attendance_tuition_invoice_and_xlsx_export(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    login_rate_limiter.reset()
    slug = _slug("eduacad")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Baku Code & IELTS Academy",
        admin_email="dean@bakuacademy.az",
        admin_password="Password1234!",
        enable_modules={
            "education": EDUCATION_PERMISSIONS,
            "invoicing": INVOICING_PERMISSIONS,
        },
    )
    csrf = await _login(api_client, "dean@bakuacademy.az", "Password1234!", slug)
    headers = {"X-CSRF-Token": csrf}

    # Create two students
    student_ids: list[str] = []
    for name in ("Rashad Aliyev", "Nigar Mammadova"):
        pr = await api_client.post(
            "/api/v1/parties",
            headers=headers,
            json={"name": name, "party_type": "person", "is_customer": True},
        )
        assert pr.status_code == 201
        sr = await api_client.post(
            "/api/v1/education/students",
            headers=headers,
            json={"company_id": str(prov.company.id), "party_id": pr.json()["id"]},
        )
        assert sr.status_code == 201
        student_ids.append(sr.json()["id"])

    # Create IELTS & Software courses
    crs_res = await api_client.post(
        "/api/v1/education/courses",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "code": "IELTS-INT",
            "name": "IELTS Academic Intensive (Band 7.5+)",
            "category": "ielts",
            "duration_weeks": 12,
            "tuition_fee": "450.00",
            "currency": "AZN",
            "installments_count": 3,
        },
    )
    assert crs_res.status_code == 201, crs_res.text
    course_id = crs_res.json()["id"]

    # Create Cohort with capacity=1 to verify capacity guard
    coh_res = await api_client.post(
        "/api/v1/education/cohorts",
        headers=headers,
        json={
            "company_id": str(prov.company.id),
            "course_id": course_id,
            "code": "IELTS-G1",
            "name": "Evening IELTS Group 1",
            "instructor_name": "Leyla Aliyeva",
            "room": "Room 204",
            "schedule_text": "Mon / Wed / Fri 19:00-21:00",
            "capacity": 1,
        },
    )
    assert coh_res.status_code == 201, coh_res.text
    cohort_id = coh_res.json()["id"]

    # Enroll first student -> succeeds with course default fee (450 AZN)
    enr1 = await api_client.post(
        "/api/v1/education/enrollments",
        headers=headers,
        json={"cohort_id": cohort_id, "student_id": student_ids[0]},
    )
    assert enr1.status_code == 201, enr1.text
    enrollment_id = enr1.json()["id"]
    assert Decimal(enr1.json()["agreed_fee"]) == Decimal("450.00")

    # Enroll second student -> 409 capacity reached
    enr2 = await api_client.post(
        "/api/v1/education/enrollments",
        headers=headers,
        json={"cohort_id": cohort_id, "student_id": student_ids[1]},
    )
    assert enr2.status_code == 409

    # Verify cohort enrolled_count == 1
    cohs = await api_client.get("/api/v1/education/cohorts")
    assert cohs.status_code == 200
    assert cohs.json()[0]["enrolled_count"] == 1

    # Record bulk class attendance and upsert same session date
    today_iso = date.today().isoformat()
    att1 = await api_client.post(
        f"/api/v1/education/cohorts/{cohort_id}/attendance",
        headers=headers,
        json={
            "session_date": today_iso,
            "entries": [{"student_id": student_ids[0], "status": "present"}],
        },
    )
    assert att1.status_code == 201, att1.text
    assert att1.json()[0]["status"] == "present"

    att2 = await api_client.post(
        f"/api/v1/education/cohorts/{cohort_id}/attendance",
        headers=headers,
        json={
            "session_date": today_iso,
            "entries": [{"student_id": student_ids[0], "status": "late", "note": "Traffic"}],
        },
    )
    assert att2.status_code == 201
    assert len(att2.json()) == 1
    assert att2.json()[0]["status"] == "late"

    # 1-click Tuition Invoice for Installment 1/3 -> 150.00 AZN
    inv_res = await api_client.post(
        f"/api/v1/education/enrollments/{enrollment_id}/create-invoice",
        headers=headers,
        json={"installment_number": 1},
    )
    assert inv_res.status_code == 201, inv_res.text
    assert Decimal(inv_res.json()["grand_total"]) == Decimal("150.00")

    # Styled 3-sheet Excel export
    xlsx_res = await api_client.get("/api/v1/exports/education.xlsx")
    assert xlsx_res.status_code == 200, xlsx_res.text
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_res.content))
    assert wb.sheetnames == ["Students", "Enrollments", "Applications"]
    assert wb["Students"].max_row == 3  # header + 2 students
    assert wb["Enrollments"].max_row == 2  # header + 1 enrollment


@pytest.mark.asyncio
async def test_education_rls_tenant_isolation(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    login_rate_limiter.reset()
    slug_a, slug_b = _slug("edua"), _slug("edub")
    prov_a = await provision_tenant(
        db_session,
        slug=slug_a,
        tenant_name="Edu Tenant A",
        admin_email="a@edua.az",
        admin_password="Password1234!",
        enable_modules={"education": EDUCATION_PERMISSIONS},
    )
    await provision_tenant(
        db_session,
        slug=slug_b,
        tenant_name="Edu Tenant B",
        admin_email="b@edub.az",
        admin_password="Password1234!",
        enable_modules={"education": EDUCATION_PERMISSIONS},
    )

    csrf_a = await _login(api_client, "a@edua.az", "Password1234!", slug_a)
    pr_a = await api_client.post(
        "/api/v1/parties",
        headers={"X-CSRF-Token": csrf_a},
        json={"name": "Secret Student A", "party_type": "person", "is_customer": True},
    )
    st_a = await api_client.post(
        "/api/v1/education/students",
        headers={"X-CSRF-Token": csrf_a},
        json={"company_id": str(prov_a.company.id), "party_id": pr_a.json()["id"]},
    )
    assert st_a.status_code == 201
    st_a_id = st_a.json()["id"]

    await _login(api_client, "b@edub.az", "Password1234!", slug_b)
    list_b = await api_client.get("/api/v1/education/students")
    assert list_b.status_code == 200
    assert list_b.json()["total"] == 0
    get_b = await api_client.get(f"/api/v1/education/students/{st_a_id}")
    assert get_b.status_code == 404
