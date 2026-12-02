"""Phase 3 real PostgreSQL 16 proofs: Accounting Core, DB immutability, AZ Pack, Connectors."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.app.main import create_app
from corebase.core.bootstrap import provision_tenant
from corebase.core.db import set_tenant_context
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS

PHASE3_MODULES = {
    "invoicing": INVOICING_PERMISSIONS,
    "accounting": ACCOUNTING_PERMISSIONS,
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
async def test_az_pack_double_entry_four_eyes_immutability_reversal_and_connector(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug = _slug("acct")
    prov = await provision_tenant(
        db_session,
        slug=slug,
        tenant_name="Baku Finance MMC",
        admin_email=f"admin@{slug}.test",
        admin_password="StrongPassword123!",
        enable_modules=PHASE3_MODULES,
    )
    csrf_admin = await _login(api_client, f"admin@{slug}.test", "StrongPassword123!", slug)
    h_admin = {"X-CSRF-Token": csrf_admin}

    # 1. Create a second reviewer user for four-eyes journal posting
    rev_res = await api_client.post(
        "/api/v1/users",
        headers=h_admin,
        json={
            "email": f"rev@{slug}.test",
            "display_name": "Chief Accountant",
            "password": "ReviewerPass123!",
        },
    )
    rev_id = rev_res.json()["id"]
    admin_role_id = (await api_client.get("/api/v1/roles")).json()[0]["id"]
    await api_client.post(
        "/api/v1/role-assignments",
        headers=h_admin,
        json={"user_id": rev_id, "role_id": admin_role_id, "scope_type": "tenant"},
    )

    # 2. Verify Azerbaijan Localization Pack tax rules & CoA seeding
    tax_rules = await api_client.get(
        "/api/v1/localization/AZ/tax-rules", params={"as_of": "2026-11-26"}
    )
    assert tax_rules.status_code == 200
    rule_codes = {r["code"] for r in tax_rules.json()}
    assert {"AZ_VAT_18", "AZ_VAT_0", "AZ_SIMPLIFIED_2"}.issubset(rule_codes)

    coa_res = await api_client.post(
        f"/api/v1/accounting/companies/{prov.company.id}/seed-coa", headers=h_admin
    )
    assert coa_res.status_code == 201
    accts = {a["code"]: a["id"] for a in coa_res.json()}
    assert {"211", "223", "521", "531", "601", "721"}.issubset(accts.keys())

    # 3. Create Sales Journal + open Fiscal Period (Nov 2026)
    journal_res = await api_client.post(
        "/api/v1/accounting/journals",
        headers=h_admin,
        json={
            "company_id": str(prov.company.id),
            "code": "SAL",
            "name": "Sales Journal",
            "journal_type": "sales",
        },
    )
    assert journal_res.status_code == 201
    journal_id = journal_res.json()["id"]

    today = date.today()
    today_iso = today.isoformat()
    year_start = date(today.year, 1, 1).isoformat()
    year_end = date(today.year, 12, 31).isoformat()

    period_res = await api_client.post(
        "/api/v1/accounting/periods",
        headers=h_admin,
        json={
            "company_id": str(prov.company.id),
            "code": f"FY-{today.year}",
            "start_date": year_start,
            "end_date": year_end,
        },
    )
    assert period_res.status_code == 201
    period_id = period_res.json()["id"]

    # 4. Unbalanced manual draft rejected (422)
    unbal = await api_client.post(
        "/api/v1/accounting/entries",
        headers=h_admin,
        json={
            "company_id": str(prov.company.id),
            "journal_id": journal_id,
            "entry_date": today_iso,
            "lines": [
                {"account_id": accts["211"], "debit": "100.00", "credit": "0"},
                {"account_id": accts["601"], "debit": "0", "credit": "99.00"},
            ],
        },
    )
    assert unbal.status_code == 422

    # 5. Issue a real Invoice -> generate balanced Accounting draft via connector (idempotent!)
    party = await api_client.post(
        "/api/v1/parties",
        headers=h_admin,
        json={"name": "AZ Client", "is_customer": True},
    )
    inv = await api_client.post(
        "/api/v1/invoicing/invoices",
        headers=h_admin,
        json={
            "company_id": str(prov.company.id),
            "party_id": party.json()["id"],
            "currency": "AZN",
            "lines": [
                {
                    "description": "ERP Annual Plan",
                    "quantity": "1",
                    "unit_price": "1000.00",
                    "tax_rate": "18",
                }
            ],
        },
    )
    inv_id = inv.json()["id"]
    await api_client.post(f"/api/v1/invoicing/invoices/{inv_id}/issue", headers=h_admin)

    draft_body = {
        "journal_id": journal_id,
        "ar_account_id": accts["211"],
        "revenue_account_id": accts["601"],
        "tax_account_id": accts["521"],
    }
    je1 = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_id}/create-journal-draft",
        headers=h_admin,
        json=draft_body,
    )
    je2 = await api_client.post(
        f"/api/v1/invoicing/invoices/{inv_id}/create-journal-draft",
        headers=h_admin,
        json=draft_body,
    )
    assert je1.status_code == 201 and je2.status_code == 201
    assert je1.json()["id"] == je2.json()["id"]
    assert je1.json()["total_debit"] == "1180.000000"
    assert je1.json()["total_credit"] == "1180.000000"
    entry_id = je1.json()["id"]

    # Creator cannot self-post (four-eyes separation -> 403)
    self_post = await api_client.post(
        f"/api/v1/accounting/entries/{entry_id}/post", headers=h_admin
    )
    assert self_post.status_code == 403

    # Reviewer posts cleanly -> JE-00001
    app_rev = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app_rev), base_url="http://testserver"
    ) as rev:
        csrf_rev = await _login(rev, f"rev@{slug}.test", "ReviewerPass123!", slug)
        h_rev = {"X-CSRF-Token": csrf_rev}

        posted = await rev.post(f"/api/v1/accounting/entries/{entry_id}/post", headers=h_rev)
        assert posted.status_code == 200, posted.text
        assert posted.json()["status"] == "posted"
        assert posted.json()["entry_number"] == "JE-00001"
        line_id = posted.json()["lines"][0]["id"]

        # Trial Balance proves exact debit == credit == 1180.000000
        tb = await rev.get(
            "/api/v1/accounting/trial-balance",
            params={"company_id": str(prov.company.id), "as_of": year_end},
        )
        assert tb.status_code == 200
        assert tb.json()["total_debit"] == "1180.000000"
        assert tb.json()["total_credit"] == "1180.000000"

        # Account activity drill-down returns posted AR line
        act = await rev.get(f"/api/v1/accounting/accounts/{accts['211']}/activity")
        assert act.status_code == 200
        assert act.json()["total"] == 1
        assert act.json()["items"][0]["debit"] == "1180.000000"

        # DB trigger enforces immutability on posted entries & lines
        await set_tenant_context(db_session, prov.tenant.id)
        with pytest.raises(DBAPIError):
            await db_session.execute(
                text("UPDATE acct_journal_lines SET debit = 999 WHERE id = :id"),
                {"id": uuid.UUID(line_id)},
            )
        await db_session.rollback()

        await set_tenant_context(db_session, prov.tenant.id)
        with pytest.raises(DBAPIError):
            await db_session.execute(
                text("DELETE FROM acct_journal_entries WHERE id = :id"),
                {"id": uuid.UUID(entry_id)},
            )
        await db_session.rollback()

        # Compensating reversal nets balances back to 0.000000 (idempotent on repeat!)
        r1 = await rev.post(
            f"/api/v1/accounting/entries/{entry_id}/reverse",
            headers=h_rev,
            json={"reversal_date": today_iso},
        )
        r2 = await rev.post(
            f"/api/v1/accounting/entries/{entry_id}/reverse",
            headers=h_rev,
            json={"reversal_date": today_iso},
        )
        assert r1.status_code == 201 and r2.status_code == 201
        assert r1.json()["id"] == r2.json()["id"]
        assert r1.json()["entry_number"] == "JE-00002"

        tb_after = await rev.get(
            "/api/v1/accounting/trial-balance",
            params={"company_id": str(prov.company.id), "as_of": year_end},
        )
        ar_row = next(r for r in tb_after.json()["rows"] if r["code"] == "211")
        assert ar_row["net_balance"] == "0.000000"

        # Closing period blocks posting a new draft dated inside it
        await rev.post(f"/api/v1/accounting/periods/{period_id}/close", headers=h_rev)
        blocked_draft = await api_client.post(
            "/api/v1/accounting/entries",
            headers=h_admin,
            json={
                "company_id": str(prov.company.id),
                "journal_id": journal_id,
                "entry_date": today_iso,
                "lines": [
                    {"account_id": accts["223"], "debit": "50.00", "credit": "0"},
                    {"account_id": accts["601"], "debit": "0", "credit": "50.00"},
                ],
            },
        )
        assert blocked_draft.status_code == 201
        post_closed = await rev.post(
            f"/api/v1/accounting/entries/{blocked_draft.json()['id']}/post", headers=h_rev
        )
        assert post_closed.status_code == 409
