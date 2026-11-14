"""Account balance reporting on the standalone app and real PostgreSQL."""

from decimal import Decimal
from uuid import uuid4

import pytest

from pg_test_harness import PG_BIN
from pg_test_harness.tests.conftest import login_token, provision_account, seed_user
from pg_test_harness.tests.test_module_composition import _client, activate

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL binaries required")


def test_balances_keep_exact_posted_history_and_scope():
    tenant = provision_account("account-balances")
    client = _client(["accounting"])
    try:
        token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "accounting")

        def post(path, body, expected=201, headers=auth):
            result = client.post(f"/api/v1{path}", json=body, headers=headers)
            assert result.status_code == expected, result.text
            return result.json()

        company = post("/companies", {"name": "Main", "currency": "USD"})["id"]
        other_company = post("/companies", {"name": "Other", "currency": "USD"})["id"]

        def account(company_id, code, name, account_type, normal):
            return post(
                "/accounting/accounts",
                {
                    "company_id": company_id,
                    "account_code": code,
                    "account_name": name,
                    "account_class": int(code[0]),
                    "account_type": account_type,
                    "normal_balance": normal,
                    "currency": "USD",
                },
            )["id"]

        cash = account(company, "100", "Cash", "ASSET", "DEBIT")
        revenue = account(company, "400", "Revenue", "REVENUE", "CREDIT")
        account(other_company, "100", "Other cash", "ASSET", "DEBIT")
        journal = post(
            "/accounting/journals",
            {
                "company_id": company,
                "journal_code": "GEN",
                "journal_name": "General",
                "journal_type": "GENERAL",
            },
        )["id"]
        dates = {"start_date": "2026-01-01", "end_date": "2026-12-31"}
        year = post(
            "/accounting/fiscal-years",
            {
                "company_id": company,
                "year_name": "2026",
                **dates,
            },
        )["id"]
        period = post(
            "/accounting/fiscal-periods",
            {
                "company_id": company,
                "fiscal_year_id": year,
                "period_name": "2026",
                "period_number": 1,
                **dates,
            },
        )["id"]

        def member(name, grants):
            email = f"{name}@balances.test"
            seed_user(
                tenant.tenant_id,
                email=email,
                password="balance-member-1",
                display_name=name,
                permissions=grants,
            )
            member_token = login_token(client, tenant.slug, email, "balance-member-1")
            return {"Authorization": f"Bearer {member_token}"}

        accounts_read = "corebase.accounting.accounts.read"
        entries_read = "corebase.accounting.entries.read"
        reader = member("reader", (accounts_read, entries_read))
        checker = member(
            "checker", ("corebase.accounting.entries.post", "corebase.accounting.entries.reverse")
        )

        def report(as_of, company_id=company, headers=reader, **page):
            return client.get(
                "/api/v1/accounting/balances",
                params={
                    "company_id": company_id,
                    "as_of": as_of,
                    **page,
                },
                headers=headers,
            )

        def balances(day):
            result = report(day)
            assert result.status_code == 200, result.text
            rows = result.json()
            assert [row["id"] for row in rows] == [cash, revenue]
            assert all(
                isinstance(row[field], str)
                for row in rows
                for field in ("debit", "credit", "balance")
            )
            return [Decimal(row["balance"]) for row in rows]

        def activity(day, company_id=company, headers=reader, **page):
            return client.get(
                f"/api/v1/accounting/accounts/{cash}/activity",
                params={"company_id": company_id, "as_of": day, **page},
                headers=headers,
            )

        amount = "99999999999999.000001"

        def draft(day, memo):
            return post(
                "/accounting/entries",
                {
                    "company_id": company,
                    "journal_id": journal,
                    "period_id": period,
                    "entry_date": day,
                    "memo": memo,
                    "lines": [
                        {
                            "account_id": cash,
                            "line_number": 1,
                            "currency": "USD",
                            "amount_currency": amount,
                            "debit_amount": amount,
                        },
                        {
                            "account_id": revenue,
                            "line_number": 2,
                            "currency": "USD",
                            "amount_currency": amount,
                            "credit_amount": amount,
                        },
                    ],
                },
            )["id"]

        draft("2026-10-01", "Cash regular")
        first = draft("2026-10-02", "Cash 100%")
        second = draft("2026-10-03", "Cash 200%")
        for entry in (first, second):
            post(
                f"/accounting/entries/{entry}/post",
                {},
                200,
                {**checker, "Idempotency-Key": str(uuid4())},
            )
        reversal = post(
            f"/accounting/entries/{first}/reverse",
            {
                "reason": "Correction",
                "accounting_date": "2026-10-04",
            },
            headers=checker,
        )["id"]

        def entries(company_id=company, headers=reader, **filters):
            return client.get(
                "/api/v1/accounting/entries",
                params={"company_id": company_id, **filters},
                headers=headers,
            )

        filters = {"q": " CASH ", "date_from": "2026-10-02", "date_to": "2026-10-03"}
        assert [row["id"] for row in entries(**filters, limit=1).json()] == [second]
        assert [row["id"] for row in entries(**filters, limit=1, offset=1).json()] == [first]
        assert entries(**filters, limit=1, offset=2).json() == []
        assert [row["id"] for row in entries(**filters, status="POSTED").json()] == [second]
        assert [row["id"] for row in entries(**filters, journal_id=journal, limit=1).json()] == [
            second
        ]
        assert entries(**filters, journal_id=uuid4()).json() == []
        assert [row["id"] for row in entries(q="%", date_to="2026-10-03").json()] == [second, first]
        reference = entries(**filters, limit=1).json()[0]["entry_number"]
        assert [row["id"] for row in entries(q=reference.lower(), status="POSTED").json()] == [
            second
        ]
        assert entries(company_id=other_company, **filters).json() == []
        assert entries(date_from="2026-10-03", date_to="2026-10-02").status_code == 422
        assert entries(q="x" * 161).status_code == 422
        assert balances("2026-10-01") == [0, 0]
        assert balances("2026-10-02") == [Decimal(amount), -Decimal(amount)]
        assert balances("2026-10-03") == [
            Decimal("199999999999998.000002"),
            Decimal("-199999999999998.000002"),
        ]
        assert balances("2026-10-04") == [Decimal(amount), -Decimal(amount)]
        assert activity("2026-10-01").json() == []
        historical = activity("2026-10-02").json()
        assert [(line["entry_id"], line["status"]) for line in historical] == [(first, "REVERSED")]
        rows = activity("2026-10-04").json()
        assert [line["entry_id"] for line in rows] == [reversal, second, first]
        assert rows[0]["reversal_of_entry_id"] == first
        assert sum(Decimal(line["debit"]) - Decimal(line["credit"]) for line in rows) == Decimal(
            amount
        )
        assert activity("2026-10-04", limit=1, offset=1).json() == [rows[1]]
        assert activity("2026-10-04", company_id=other_company).json() == []
        assert activity("2026-10-04", headers=checker).status_code == 403
        assert report("2026-10-04", limit=1, offset=1).json()[0]["id"] == revenue
        other_rows = report("2026-10-04", company_id=other_company).json()
        assert [(row["account_name"], Decimal(row["balance"])) for row in other_rows] == [
            ("Other cash", Decimal(0))
        ]
        assert report("2026-02-30").status_code == 422
        assert report("2026-10-04", limit=5000).status_code == 422
        assert report("2026-10-04", headers={}).status_code == 401
        for grant in (accounts_read, entries_read):
            headers = member(grant.split(".")[2], (grant,))
            assert report("2026-10-04", headers=headers).status_code == 403
            if grant == accounts_read:
                assert entries(headers=headers, **filters).status_code == 403

        other = provision_account("other-balances")
        other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
        activate(client, other_token, "accounting")
        assert report("2026-10-04", headers={"Authorization": f"Bearer {other_token}"}).json() == []
        assert entries(headers={"Authorization": f"Bearer {other_token}"}, **filters).json() == []
        assert (
            activity("2026-10-04", headers={"Authorization": f"Bearer {other_token}"}).json() == []
        )
        post("/modules/disable", {"module": "corebase.accounting"}, 200)
        assert report("2026-10-04").status_code == 403
        assert activity("2026-10-04").status_code == 403
    finally:
        client.aclose()
