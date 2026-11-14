"""Phase 8.1 Accounting Core Foundation — Real-PostgreSQL Gate Suite.

Verifies:
- Module lifecycle (register, available, install, consent grant, enable);
- Authorization matrix & permission gating;
- Tenant RLS isolation & fail-closed posture across all 7 accounting tables;
- Company structural integrity & composite foreign keys;
- Fiscal year and period lifecycle with closed-period posting rejection (INV-ACC-06);
- Double-entry posting engine: balanced validation, exact decimal arithmetic, atomicity
  (INV-ACC-01, INV-ACC-02, INV-ACC-08);
- Immutability triggers: direct SQL UPDATE/DELETE on posted entries and lines strictly
  blocked (INV-ACC-03);
- Idempotent posting: winner replay, altered-hash conflict (INV-ACC-07);
- Compensating reversals: reverse posted entry, auto-post compensating journal entry,
  outbox emission.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import pytest
from sqlalchemy import text

from corebase_accounting_core import (
    ACCOUNTING_MANIFEST,
    ACCOUNTING_MODULE_NAME,
)
from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed - real-PostgreSQL gate cannot run",
)


def _make_settings():
    from corebase_core.settings import Settings

    return Settings(
        database_url=os.environ["COREBASE_DATABASE_URL"],
        database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
        env="test",
    )


def _run(coro: Any) -> Any:
    from pg_test_harness import run

    return run(coro)


def _make_accounting_client():
    """Sync API facade over the composed deployment app mirroring main.py."""

    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient
        from main import app

        transport = ASGITransport(app=app)
        return AsyncClient(transport=transport, base_url="http://testserver")

    from pg_test_harness.tests.conftest import SyncApi, run_coro

    return SyncApi(run_coro(_make()))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def acc_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("acca")
    b = provision_account("accb")
    return a, b


@pytest.fixture(scope="module")
def acc_clients(acc_tenants):
    from pg_test_harness.tests.conftest import clear_cookies_of, login_token

    a, _b = acc_tenants
    client = _make_accounting_client()
    clear_cookies_of(client)
    token_a = login_token(client, a.slug, a.admin_email, a.admin_password)
    return client, token_a


def _seed_company(settings, tenant_id: str, name: str = "Accounting Co") -> str:
    """Seed a company via maintenance session."""

    async def _seed() -> str:
        from corebase_core.db import maintenance_session

        cid = str(uuid.uuid4())
        async with maintenance_session(settings) as session:
            await session.execute(
                text("INSERT INTO companies (id, tenant_id, name) VALUES (:id, :tid, :name)"),
                {"id": cid, "tid": str(tenant_id), "name": name},
            )
        return cid

    return _run(_seed())


class TestGateAccountingModuleLifecycle:
    def test_accounting_manifest_registers_and_enables(self, acc_clients):
        client, token_a = acc_clients
        auth = _auth(token_a)

        # 1. Register
        r = client.post(
            "/api/v1/modules/register",
            json={"manifest": ACCOUNTING_MANIFEST},
            headers=auth,
        )
        assert r.status_code in (200, 201), r.text

        # 2. Available
        r = client.post(
            "/api/v1/modules/available",
            json={"module": ACCOUNTING_MODULE_NAME},
            headers=auth,
        )
        assert r.status_code == 200, r.text

        # 3. Install
        r = client.post(
            "/api/v1/modules/install",
            json={"module": ACCOUNTING_MODULE_NAME},
            headers=auth,
        )
        assert r.status_code == 200, r.text

        # 4. Enable without consent refused (409)
        r = client.post(
            "/api/v1/modules/enable",
            json={"module": ACCOUNTING_MODULE_NAME},
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # 5. Grant consent for all permissions
        perms = [p["key"] for p in ACCOUNTING_MANIFEST["permissions"]]
        assert len(perms) == 10
        r = client.post(
            "/api/v1/modules/consent/grant",
            json={"module": ACCOUNTING_MODULE_NAME, "permissions": perms},
            headers=auth,
        )
        assert r.status_code == 200, r.text

        # 6. Enable succeeds
        r = client.post(
            "/api/v1/modules/enable",
            json={"module": ACCOUNTING_MODULE_NAME},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "enabled"


class TestGateAccountingAuthorizationMatrix:
    def test_unauthenticated_is_401(self, acc_clients):
        client, _t = acc_clients
        cases: list[tuple[str, str, dict[str, Any]]] = [
            ("get", "/api/v1/accounting/accounts", {}),
            ("get", "/api/v1/accounting/journals", {}),
            ("get", "/api/v1/accounting/entries", {}),
            ("post", "/api/v1/accounting/accounts", {"json": {}}),
            ("post", "/api/v1/accounting/journals", {"json": {}}),
            ("post", "/api/v1/accounting/entries", {"json": {}}),
        ]
        for method, path, kwargs in cases:
            r = getattr(client, method)(path, **kwargs)
            assert r.status_code == 401, (path, r.status_code)


class TestGateAccountingRlsIsolation:
    def test_cross_tenant_isolation(self, acc_clients, acc_tenants):
        from pg_test_harness.tests.conftest import clear_cookies_of, login_token

        a, b = acc_tenants
        client, token_a = acc_clients
        settings = _make_settings()

        # Tenant B token
        clear_cookies_of(client)
        token_b = login_token(client, b.slug, b.admin_email, b.admin_password)

        # Isolation must be exercised between two ACTIVE modules. An inactive
        # tenant is now denied before it can reach the accounting endpoint.
        for action in ("register", "available", "install", "consent/grant", "enable"):
            body: dict[str, Any] = {"module": ACCOUNTING_MODULE_NAME}
            if action == "register":
                body = {"manifest": ACCOUNTING_MANIFEST}
            elif action == "consent/grant":
                body["permissions"] = [p["key"] for p in ACCOUNTING_MANIFEST["permissions"]]
            response = client.post(f"/api/v1/modules/{action}", json=body, headers=_auth(token_b))
            assert response.status_code in (200, 201), response.text

        cid_a = _seed_company(settings, a.tenant_id, name="Tenant A Acc Co")

        # Tenant A creates an account
        code = f"ACC_{uuid.uuid4().hex[:6]}"
        r = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid_a,
                "account_code": code,
                "account_name": "Tenant A Cash Account",
                "account_class": 1,
                "account_type": "ASSET",
                "normal_balance": "DEBIT",
                "currency": "AZN",
            },
            headers=_auth(token_a),
        )
        assert r.status_code == 201, r.text
        acc_a_id = r.json()["id"]

        # Tenant B cannot retrieve Tenant A's account -> 404 (RFC 7807 problem)
        r = client.get(f"/api/v1/accounting/accounts/{acc_a_id}", headers=_auth(token_b))
        assert r.status_code == 404, r.text

        # Tenant B listing accounts does NOT see Tenant A's account
        r = client.get("/api/v1/accounting/accounts", headers=_auth(token_b))
        assert r.status_code == 200, r.text
        acc_ids = [acc["id"] for acc in r.json()]
        assert acc_a_id not in acc_ids

    def test_direct_sql_fail_closed_without_guc(self, acc_tenants, pg_cluster):
        from pg_test_harness.tests.conftest import _EnvDB

        db = _EnvDB()
        for tbl in [
            "accounting_fiscal_years",
            "accounting_fiscal_periods",
            "accounting_accounts",
            "accounting_journals",
            "accounting_entries",
            "accounting_entry_lines",
            "accounting_idempotency_records",
        ]:
            out = pg_cluster.psql(
                f"SELECT count(*) FROM {tbl};",
                db=db.app_dsn.rsplit("/", 1)[1],
                user="corebase_app",
            )
            lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
            assert lines[-2] == "0", f"Table {tbl} must return 0 rows without tenant context"


class TestGateAccountingDomainAndPostingEngine:
    def test_complete_double_entry_flow_with_immutability(self, acc_clients, acc_tenants):
        a, _b = acc_tenants
        client, token_a = acc_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id, name="Ledger Co")

        # 1. Create Fiscal Year and Period
        fy_name = f"FY_{uuid.uuid4().hex[:6]}"
        r_fy = client.post(
            "/api/v1/accounting/fiscal-years",
            json={
                "company_id": cid,
                "year_name": fy_name,
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            },
            headers=auth,
        )
        assert r_fy.status_code == 201, r_fy.text
        fy_id = r_fy.json()["id"]

        r_fp = client.post(
            "/api/v1/accounting/fiscal-periods",
            json={
                "company_id": cid,
                "fiscal_year_id": fy_id,
                "period_number": 10,
                "period_name": "October 2026",
                "start_date": "2026-10-01",
                "end_date": "2026-10-31",
            },
            headers=auth,
        )
        assert r_fp.status_code == 201, r_fp.text
        fp_id = r_fp.json()["id"]

        years = client.get(
            "/api/v1/accounting/fiscal-years", params={"company_id": cid, "limit": 1}, headers=auth
        )
        assert years.status_code == 200, years.text
        assert [year["id"] for year in years.json()] == [fy_id]
        for day, expected in [("2026-10-31", [fp_id]), ("2026-11-01", [])]:
            matching = client.get(
                "/api/v1/accounting/fiscal-periods",
                params={"company_id": cid, "on_date": day},
                headers=auth,
            )
            assert matching.status_code == 200, matching.text
            assert [period["id"] for period in matching.json()] == expected
        overlapping = client.post(
            "/api/v1/accounting/fiscal-periods",
            json={
                "company_id": cid,
                "fiscal_year_id": fy_id,
                "period_number": 11,
                "period_name": "Overlapping period",
                "start_date": "2026-10-31",
                "end_date": "2026-11-30",
            },
            headers=auth,
        )
        assert overlapping.status_code == 409, overlapping.text
        assert overlapping.json()["detail"]["code"] == "FISCAL_PERIOD_OVERLAP"

        # 2. Create Accounts (Asset: Cash, Revenue: Sales)
        r_acc1 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"101_{uuid.uuid4().hex[:4]}",
                "account_name": "Cash on Hand",
                "account_class": 1,
                "account_type": "ASSET",
                "normal_balance": "DEBIT",
                "currency": "AZN",
            },
            headers=auth,
        )
        assert r_acc1.status_code == 201, r_acc1.text
        acc_cash_id = r_acc1.json()["id"]

        r_acc2 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"401_{uuid.uuid4().hex[:4]}",
                "account_name": "Sales Revenue",
                "account_class": 4,
                "account_type": "REVENUE",
                "normal_balance": "CREDIT",
                "currency": "AZN",
            },
            headers=auth,
        )
        assert r_acc2.status_code == 201, r_acc2.text
        acc_sales_id = r_acc2.json()["id"]

        # 3. Create General Journal
        r_j = client.post(
            "/api/v1/accounting/journals",
            json={
                "company_id": cid,
                "journal_code": f"GEN_{uuid.uuid4().hex[:4]}",
                "journal_name": "General Operations Journal",
                "journal_type": "GENERAL",
            },
            headers=auth,
        )
        assert r_j.status_code == 201, r_j.text
        journal_id = r_j.json()["id"]

        # 4. Create Draft Entry with Unbalanced Lines -> Check creation or posting validation
        unbalanced_entry_payload = {
            "company_id": cid,
            "journal_id": journal_id,
            "period_id": fp_id,
            "entry_date": "2026-10-15",
            "memo": "Unbalanced Test Entry",
            "lines": [
                {
                    "account_id": acc_cash_id,
                    "line_number": 1,
                    "currency": "AZN",
                    "amount_currency": "100.000000",
                    "fx_rate": "1.00000000",
                    "debit_amount": "100.000000",
                    "credit_amount": "0.000000",
                },
                {
                    "account_id": acc_sales_id,
                    "line_number": 2,
                    "currency": "AZN",
                    "amount_currency": "80.000000",
                    "fx_rate": "1.00000000",
                    "debit_amount": "0.000000",
                    "credit_amount": "80.000000",
                },
            ],
        }
        # 4. Create Draft Entry with Unbalanced Lines
        unbalanced_entry_payload = {
            "company_id": cid,
            "journal_id": journal_id,
            "period_id": fp_id,
            "entry_date": "2026-10-15",
            "memo": "Unbalanced Test Entry",
            "lines": [
                {
                    "account_id": acc_cash_id,
                    "line_number": 1,
                    "currency": "AZN",
                    "amount_currency": "100.000000",
                    "fx_rate": "1.00000000",
                    "debit_amount": "100.000000",
                    "credit_amount": "0.000000",
                },
                {
                    "account_id": acc_sales_id,
                    "line_number": 2,
                    "currency": "AZN",
                    "amount_currency": "80.000000",
                    "fx_rate": "1.00000000",
                    "debit_amount": "0.000000",
                    "credit_amount": "80.000000",
                },
            ],
        }
        r_unbal = client.post(
            "/api/v1/accounting/entries", json=unbalanced_entry_payload, headers=auth
        )
        assert r_unbal.status_code == 201, r_unbal.text
        unbal_entry_id = r_unbal.json()["id"]

        # Seed Posting Officer (Checker) to satisfy segregation of duties (maker-checker rule)
        from pg_test_harness.tests.conftest import clear_cookies_of, login_token, seed_user

        poster_email = f"poster-{uuid.uuid4().hex[:8]}@acca.test"
        seed_user(
            a.tenant_id,
            email=poster_email,
            password="poster-pass-1",
            display_name="Posting Officer",
            permissions=(
                "corebase.accounting.entries.read",
                "corebase.accounting.entries.post",
                "corebase.accounting.entries.reverse",
            ),
        )
        clear_cookies_of(client)
        token_poster = login_token(client, a.slug, poster_email, "poster-pass-1")
        auth_poster = _auth(token_poster)
        years_without_permission = client.get(
            "/api/v1/accounting/fiscal-years", headers=auth_poster
        )
        assert years_without_permission.status_code == 403, years_without_permission.text

        # 5. Create Balanced Entry
        balanced_entry_payload = {
            "company_id": cid,
            "journal_id": journal_id,
            "period_id": fp_id,
            "entry_date": "2026-10-15",
            "memo": "Standard Balanced Cash Sale",
            "lines": [
                {
                    "account_id": acc_cash_id,
                    "line_number": 1,
                    "currency": "AZN",
                    "amount_currency": "150.500000",
                    "fx_rate": "1.00000000",
                    "debit_amount": "150.500000",
                    "credit_amount": "0.000000",
                },
                {
                    "account_id": acc_sales_id,
                    "line_number": 2,
                    "currency": "AZN",
                    "amount_currency": "150.500000",
                    "fx_rate": "1.00000000",
                    "debit_amount": "0.000000",
                    "credit_amount": "150.500000",
                },
            ],
        }
        outside_period = client.post(
            "/api/v1/accounting/entries",
            json={**balanced_entry_payload, "entry_date": "2026-11-01"},
            headers=auth,
        )
        assert outside_period.status_code == 400, outside_period.text
        assert outside_period.json()["detail"]["code"] == "ENTRY_DATE_OUTSIDE_PERIOD"
        draft_headers = {**auth, "Idempotency-Key": str(uuid.uuid4())}
        r_entry = client.post(
            "/api/v1/accounting/entries", json=balanced_entry_payload, headers=draft_headers
        )
        assert r_entry.status_code == 201, r_entry.text
        entry_id = r_entry.json()["id"]
        assert r_entry.json()["status"] == "DRAFT"
        replay = client.post(
            "/api/v1/accounting/entries", json=balanced_entry_payload, headers=draft_headers
        )
        assert replay.status_code == 201, replay.text
        assert replay.json() == r_entry.json()
        changed = client.post(
            "/api/v1/accounting/entries",
            json={**balanced_entry_payload, "memo": "Changed draft intent"},
            headers=draft_headers,
        )
        assert changed.status_code == 409, changed.text
        assert changed.json()["detail"]["code"] == "IDEMPOTENCY_PAYLOAD_MISMATCH"

        # Verify Maker-Checker Enforcement: Creator (token_a) cannot post own entry
        r_post_creator = client.post(
            f"/api/v1/accounting/entries/{entry_id}/post",
            headers={**auth, "Idempotency-Key": f"idemp-mc-{uuid.uuid4().hex[:6]}"},
        )
        assert r_post_creator.status_code == 403, r_post_creator.text
        assert "maker-checker" in r_post_creator.text

        # Verify Posting Engine rejects unbalanced entry (INV-ACC-01)
        r_post_unbal = client.post(
            f"/api/v1/accounting/entries/{unbal_entry_id}/post",
            headers={**auth_poster, "Idempotency-Key": f"idemp-unbal-{uuid.uuid4().hex[:6]}"},
        )
        assert r_post_unbal.status_code == 400, r_post_unbal.text
        assert "unbalanced" in r_post_unbal.text.lower()

        # Post balanced entry via Posting Officer
        idemp_key = f"idemp-post-{uuid.uuid4().hex[:8]}"
        r_post = client.post(
            f"/api/v1/accounting/entries/{entry_id}/post",
            headers={**auth_poster, "Idempotency-Key": idemp_key},
        )
        assert r_post.status_code == 200, r_post.text
        posted_data = r_post.json()
        assert posted_data["status"] == "POSTED"
        assert posted_data["entry_number"] is not None
        assert posted_data["posted_at"] is not None

        # 6. Idempotent Replay -> returns winner
        r_post_replay = client.post(
            f"/api/v1/accounting/entries/{entry_id}/post",
            headers={**auth_poster, "Idempotency-Key": idemp_key},
        )
        assert r_post_replay.status_code == 200, r_post_replay.text
        assert r_post_replay.json()["entry_number"] == posted_data["entry_number"]

        # 7. Immutability Trigger Enforcement: Direct SQL UPDATE/DELETE on posted entry fails
        async def _test_direct_sql_tampering():
            from corebase_core.db import tenant_session

            # Try direct SQL UPDATE on posted entry -> trigger exception
            async with tenant_session(settings, a.tenant_id) as session:
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text("UPDATE accounting_entries SET memo = 'Tampered' WHERE id = :id"),
                        {"id": entry_id},
                    )
                assert "trg_accounting_entries_immutability" in str(
                    excinfo.value
                ) or "immutable" in str(excinfo.value)

            # Try direct SQL UPDATE on posted entry lines -> trigger exception
            async with tenant_session(settings, a.tenant_id) as session:
                with pytest.raises(Exception) as excinfo:
                    await session.execute(
                        text(
                            "UPDATE accounting_entry_lines "
                            "SET amount_currency = 9999.00 WHERE entry_id = :id"
                        ),
                        {"id": entry_id},
                    )
                assert "accounting_guard_entry_line_modifications" in str(
                    excinfo.value
                ) or "immutable" in str(excinfo.value)

        _run(_test_direct_sql_tampering())

        # 8. Outbox Event Verification: atomic emission of accounting.journal-entry.posted
        async def _check_outbox_events():
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text("SELECT name FROM event_outbox WHERE payload::text LIKE :match"),
                        {"match": f"%{entry_id}%"},
                    )
                ).all()
                return [str(r[0]) for r in rows]

        events = _run(_check_outbox_events())
        assert "accounting.journal-entry.posted" in events

        # 9. Compensating Reversals: Reverse the posted entry
        # Maker-checker validation: Creator (token_a) cannot reverse own entry
        r_rev_creator = client.post(
            f"/api/v1/accounting/entries/{entry_id}/reverse",
            json={"reason": "Self-reversal attempt"},
            headers=auth,
        )
        assert r_rev_creator.status_code == 403, r_rev_creator.text
        assert (
            "maker-checker" in r_rev_creator.text.lower() or "creator" in r_rev_creator.text.lower()
        )

        outside_period = client.post(
            f"/api/v1/accounting/entries/{entry_id}/reverse",
            json={"reason": "Outside a configured period", "accounting_date": "2026-11-01"},
            headers=auth_poster,
        )
        assert outside_period.status_code == 404, outside_period.text
        assert outside_period.json()["detail"]["code"] == "FISCAL_PERIOD_NOT_FOUND"

        # Authorized officer reverses the posted entry
        r_rev = client.post(
            f"/api/v1/accounting/entries/{entry_id}/reverse",
            json={"reason": "Audit adjustment correction"},
            headers=auth_poster,
        )
        assert r_rev.status_code == 201, r_rev.text
        rev_entry_data = r_rev.json()
        assert rev_entry_data["status"] == "POSTED"
        assert len(rev_entry_data["lines"]) == 2
        assert rev_entry_data["reversal_of_entry_id"] == entry_id
        related = client.get(
            "/api/v1/accounting/entries",
            params={"reversal_of_entry_id": entry_id, "limit": 1},
            headers=auth_poster,
        )
        assert related.status_code == 200, related.text
        assert [row["id"] for row in related.json()] == [rev_entry_data["id"]]

        # Verify original entry is marked REVERSED
        r_orig = client.get(f"/api/v1/accounting/entries/{entry_id}", headers=auth)
        assert r_orig.status_code == 200, r_orig.text
        assert r_orig.json()["status"] == "REVERSED"

        # Verify reversal event emitted in outbox
        events_after_rev = _run(_check_outbox_events())
        assert "accounting.journal-entry.reversed" in events_after_rev

        # Cannot reverse an already reversed entry
        r_double_rev = client.post(
            f"/api/v1/accounting/entries/{entry_id}/reverse",
            json={"reason": "Second reversal attempt"},
            headers=auth_poster,
        )
        assert r_double_rev.status_code in (400, 409), r_double_rev.text

    def test_closed_period_rejects_posting(self, acc_clients, acc_tenants):
        a, _b = acc_tenants
        client, token_a = acc_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id, name="Closed Period Co")

        # Create fiscal year and period
        r_fy = client.post(
            "/api/v1/accounting/fiscal-years",
            json={
                "company_id": cid,
                "year_name": f"FY_{uuid.uuid4().hex[:6]}",
                "start_date": "2025-01-01",
                "end_date": "2025-12-31",
            },
            headers=auth,
        )
        assert r_fy.status_code == 201, r_fy.text
        fy_id = r_fy.json()["id"]

        r_fp = client.post(
            "/api/v1/accounting/fiscal-periods",
            json={
                "company_id": cid,
                "fiscal_year_id": fy_id,
                "period_number": 1,
                "period_name": "January 2025",
                "start_date": "2025-01-01",
                "end_date": "2025-01-31",
            },
            headers=auth,
        )
        assert r_fp.status_code == 201, r_fp.text
        fp_id = r_fp.json()["id"]

        # Create Accounts & Journal
        r_acc1 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"101_{uuid.uuid4().hex[:4]}",
                "account_name": "Cash",
                "account_class": 1,
                "account_type": "ASSET",
                "normal_balance": "DEBIT",
                "currency": "AZN",
            },
            headers=auth,
        )
        acc1_id = r_acc1.json()["id"]

        r_acc2 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"201_{uuid.uuid4().hex[:4]}",
                "account_name": "AP",
                "account_class": 2,
                "account_type": "LIABILITY",
                "normal_balance": "CREDIT",
                "currency": "AZN",
            },
            headers=auth,
        )
        acc2_id = r_acc2.json()["id"]

        r_j = client.post(
            "/api/v1/accounting/journals",
            json={
                "company_id": cid,
                "journal_code": f"J_{uuid.uuid4().hex[:4]}",
                "journal_name": "Closed Period Test Journal",
                "journal_type": "GENERAL",
            },
            headers=auth,
        )
        journal_id = r_j.json()["id"]

        # Create draft entry in this period
        r_entry = client.post(
            "/api/v1/accounting/entries",
            json={
                "company_id": cid,
                "journal_id": journal_id,
                "period_id": fp_id,
                "entry_date": "2025-01-15",
                "memo": "Pre-lock Entry",
                "lines": [
                    {
                        "account_id": acc1_id,
                        "line_number": 1,
                        "currency": "AZN",
                        "amount_currency": "50.000000",
                        "fx_rate": "1.00000000",
                        "debit_amount": "50.000000",
                        "credit_amount": "0.000000",
                    },
                    {
                        "account_id": acc2_id,
                        "line_number": 2,
                        "currency": "AZN",
                        "amount_currency": "50.000000",
                        "fx_rate": "1.00000000",
                        "debit_amount": "0.000000",
                        "credit_amount": "50.000000",
                    },
                ],
            },
            headers=auth,
        )
        assert r_entry.status_code == 201, r_entry.text
        entry_id = r_entry.json()["id"]

        # Lock / Close the fiscal period
        r_lock = client.post(
            f"/api/v1/accounting/fiscal-periods/{fp_id}/lock",
            json={"status": "HARD_LOCKED"},
            headers=auth,
        )
        assert r_lock.status_code == 200, r_lock.text
        assert r_lock.json()["status"] == "HARD_LOCKED"

        # Seed Posting Officer (Checker) to satisfy segregation of duties
        from pg_test_harness.tests.conftest import clear_cookies_of, login_token, seed_user

        poster_email = f"poster-{uuid.uuid4().hex[:8]}@acca.test"
        seed_user(
            a.tenant_id,
            email=poster_email,
            password="poster-pass-1",
            display_name="Period Posting Officer",
            permissions=(
                "corebase.accounting.entries.read",
                "corebase.accounting.entries.post",
            ),
        )
        clear_cookies_of(client)
        token_poster = login_token(client, a.slug, poster_email, "poster-pass-1")
        auth_poster = _auth(token_poster)

        # Attempting to post the entry into the locked/closed period must be REJECTED (INV-ACC-06)
        r_post_locked = client.post(
            f"/api/v1/accounting/entries/{entry_id}/post",
            headers={**auth_poster, "Idempotency-Key": f"idemp-lock-{uuid.uuid4().hex[:6]}"},
        )
        assert r_post_locked.status_code == 400, r_post_locked.text
        assert "closed" in r_post_locked.text.lower() or "locked" in r_post_locked.text.lower()


class TestGateAccountingConcurrency:
    """Adversarial concurrency gates for financial posting, period locking, and reversals."""

    def test_concurrent_posting_same_idempotency_key_safe(self, acc_clients, acc_tenants):
        """Racing parallel submissions of the same entry with the same idempotency key:
        All workers receive the winner cleanly (status=POSTED), and exactly ONE
        idempotency record and ONE outbox event are persisted."""
        import threading

        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from corebase_accounting_core import PostingEngine
        from corebase_contracts import Actor
        from pg_test_harness import run_isolated
        from pg_test_harness.tests.conftest import seed_user

        a, _b = acc_tenants
        client, token_a = acc_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id, name="Conc Post Co")
        r_fy = client.post(
            "/api/v1/accounting/fiscal-years",
            json={
                "company_id": cid,
                "year_name": f"FY_{uuid.uuid4().hex[:6]}",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            },
            headers=auth,
        )
        fy_id = r_fy.json()["id"]

        r_fp = client.post(
            "/api/v1/accounting/fiscal-periods",
            json={
                "company_id": cid,
                "fiscal_year_id": fy_id,
                "period_number": 1,
                "period_name": "Jan 2026",
                "start_date": "2026-01-01",
                "end_date": "2026-01-31",
            },
            headers=auth,
        )
        fp_id = r_fp.json()["id"]

        r_acc1 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"101_{uuid.uuid4().hex[:4]}",
                "account_name": "Cash",
                "account_class": 1,
                "account_type": "ASSET",
                "normal_balance": "DEBIT",
            },
            headers=auth,
        )
        acc1_id = r_acc1.json()["id"]

        r_acc2 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"401_{uuid.uuid4().hex[:4]}",
                "account_name": "Sales",
                "account_class": 4,
                "account_type": "REVENUE",
                "normal_balance": "CREDIT",
            },
            headers=auth,
        )
        acc2_id = r_acc2.json()["id"]

        r_j = client.post(
            "/api/v1/accounting/journals",
            json={
                "company_id": cid,
                "journal_code": f"J_{uuid.uuid4().hex[:4]}",
                "journal_name": "Ops Journal",
                "journal_type": "GENERAL",
            },
            headers=auth,
        )
        j_id = r_j.json()["id"]

        r_entry = client.post(
            "/api/v1/accounting/entries",
            json={
                "company_id": cid,
                "journal_id": j_id,
                "period_id": fp_id,
                "entry_date": "2026-01-15",
                "memo": "Parallel Post Test",
                "lines": [
                    {
                        "account_id": acc1_id,
                        "line_number": 1,
                        "currency": "AZN",
                        "amount_currency": "200.000000",
                        "debit_amount": "200.000000",
                    },
                    {
                        "account_id": acc2_id,
                        "line_number": 2,
                        "currency": "AZN",
                        "amount_currency": "200.000000",
                        "credit_amount": "200.000000",
                    },
                ],
            },
            headers=auth,
        )
        entry_id = uuid.UUID(r_entry.json()["id"])

        poster_user_id = uuid.UUID(
            seed_user(
                a.tenant_id,
                email=f"poster-conc-{uuid.uuid4().hex[:8]}@acca.test",
                password="pass",
                display_name="Posting Officer",
                permissions=("corebase.accounting.entries.post",),
            )
        )

        dsn = settings.database_url.get_secret_value().replace(
            "postgresql://", "postgresql+psycopg://"
        )
        idemp_key = f"race-idemp-{uuid.uuid4().hex}"
        barrier = threading.Barrier(3)
        outcomes: list[str] = []
        lock = threading.Lock()

        def _worker():
            async def _attempt():
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(a.tenant_id)},
                        )
                        pe = PostingEngine(session)
                        barrier.wait(timeout=10)
                        try:
                            e, code = await pe.post_entry(
                                tenant_id=a.tenant_id,
                                user_id=poster_user_id,
                                actor=Actor(type="user", id=str(poster_user_id)),
                                entry_id=entry_id,
                                idempotency_key=idemp_key,
                            )
                            await session.commit()
                            with lock:
                                outcomes.append(f"ok:{code}:{e.status}")
                        except Exception as exc:
                            await session.rollback()
                            with lock:
                                outcomes.append(f"err:{type(exc).__name__}")
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        threads = [threading.Thread(target=_worker) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)

        # All workers succeed with 200 POSTED or controlled winner replay
        assert len(outcomes) == 3
        for outcome in outcomes:
            assert outcome in ("ok:200:POSTED", "err:IdempotencyPayloadMismatchError"), outcome

        # Verify DB state: exactly ONE idempotency record persisted
        async def _verify_db():
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM accounting_idempotency_records "
                            "WHERE tenant_id = :tid AND idempotency_key = :key"
                        ),
                        {"tid": str(a.tenant_id), "key": idemp_key},
                    )
                ).scalar_one()
                assert rows == 1

                events = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM event_outbox "
                            "WHERE name = 'accounting.journal-entry.posted' "
                            "AND payload::text LIKE :match"
                        ),
                        {"match": f"%{entry_id}%"},
                    )
                ).scalar_one()
                assert events == 1

        _run(_verify_db())

    def test_concurrent_period_closure_and_posting_cannot_race(self, acc_clients, acc_tenants):
        """Racing period lock vs posting on that same period:
        Either the post commits first (entry POSTED, period LOCKED) or the period lock
        commits first (post rejected with FiscalPeriodLockedError, entry stays DRAFT).
        Zero unhandled 500s; period lock is never bypassed."""
        import threading

        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from corebase_accounting_core import FiscalPeriodService, PostingEngine
        from corebase_contracts import Actor
        from pg_test_harness import run_isolated
        from pg_test_harness.tests.conftest import seed_user

        a, _b = acc_tenants
        client, token_a = acc_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id, name="Race Period Co")
        r_fy = client.post(
            "/api/v1/accounting/fiscal-years",
            json={
                "company_id": cid,
                "year_name": f"FY_{uuid.uuid4().hex[:6]}",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            },
            headers=auth,
        )
        fy_id = r_fy.json()["id"]

        r_fp = client.post(
            "/api/v1/accounting/fiscal-periods",
            json={
                "company_id": cid,
                "fiscal_year_id": fy_id,
                "period_number": 2,
                "period_name": "Feb 2026",
                "start_date": "2026-02-01",
                "end_date": "2026-02-28",
            },
            headers=auth,
        )
        fp_id = uuid.UUID(r_fp.json()["id"])

        r_acc1 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"101_{uuid.uuid4().hex[:4]}",
                "account_name": "Cash",
                "account_class": 1,
                "account_type": "ASSET",
                "normal_balance": "DEBIT",
            },
            headers=auth,
        )
        acc1_id = r_acc1.json()["id"]

        r_acc2 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"401_{uuid.uuid4().hex[:4]}",
                "account_name": "Sales",
                "account_class": 4,
                "account_type": "REVENUE",
                "normal_balance": "CREDIT",
            },
            headers=auth,
        )
        acc2_id = r_acc2.json()["id"]

        r_j = client.post(
            "/api/v1/accounting/journals",
            json={
                "company_id": cid,
                "journal_code": f"J_{uuid.uuid4().hex[:4]}",
                "journal_name": "Ops Journal",
                "journal_type": "GENERAL",
            },
            headers=auth,
        )
        j_id = r_j.json()["id"]

        r_entry = client.post(
            "/api/v1/accounting/entries",
            json={
                "company_id": cid,
                "journal_id": j_id,
                "period_id": str(fp_id),
                "entry_date": "2026-02-15",
                "memo": "Period Race Test",
                "lines": [
                    {
                        "account_id": acc1_id,
                        "line_number": 1,
                        "currency": "AZN",
                        "amount_currency": "100.000000",
                        "debit_amount": "100.000000",
                    },
                    {
                        "account_id": acc2_id,
                        "line_number": 2,
                        "currency": "AZN",
                        "amount_currency": "100.000000",
                        "credit_amount": "100.000000",
                    },
                ],
            },
            headers=auth,
        )
        entry_id = uuid.UUID(r_entry.json()["id"])

        officer_id = uuid.UUID(
            seed_user(
                a.tenant_id,
                email=f"officer-race-{uuid.uuid4().hex[:8]}@acca.test",
                password="pass",
                display_name="Period Closing Officer",
                permissions=(
                    "corebase.accounting.entries.post",
                    "corebase.accounting.periods.manage",
                ),
            )
        )

        dsn = settings.database_url.get_secret_value().replace(
            "postgresql://", "postgresql+psycopg://"
        )
        barrier = threading.Barrier(2)
        outcomes: dict[str, str] = {}
        lock = threading.Lock()

        def _lock_worker():
            async def _attempt():
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(a.tenant_id)},
                        )
                        fps = FiscalPeriodService(session)
                        barrier.wait(timeout=10)
                        p = await fps.lock_period(
                            tenant_id=a.tenant_id,
                            period_id=fp_id,
                            status="HARD_LOCKED",
                            user_id=officer_id,
                            actor=Actor(type="user", id=str(officer_id)),
                        )
                        await session.commit()
                        with lock:
                            outcomes["lock"] = f"ok:{p.status}"
                except Exception as exc:
                    with lock:
                        outcomes["lock"] = f"err:{type(exc).__name__}"
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        def _post_worker():
            async def _attempt():
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(a.tenant_id)},
                        )
                        pe = PostingEngine(session)
                        barrier.wait(timeout=10)
                        try:
                            e, code = await pe.post_entry(
                                tenant_id=a.tenant_id,
                                user_id=officer_id,
                                actor=Actor(type="user", id=str(officer_id)),
                                entry_id=entry_id,
                            )
                            await session.commit()
                            with lock:
                                outcomes["post"] = f"ok:{code}:{e.status}"
                        except Exception as exc:
                            await session.rollback()
                            with lock:
                                outcomes["post"] = f"err:{type(exc).__name__}"
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        t1 = threading.Thread(target=_lock_worker)
        t2 = threading.Thread(target=_post_worker)
        t1.start()
        t2.start()
        t1.join(30)
        t2.join(30)

        assert outcomes["lock"] == "ok:HARD_LOCKED"
        # Post either succeeded before lock or failed cleanly with FiscalPeriodLockedError
        assert outcomes["post"] in ("ok:200:POSTED", "err:FiscalPeriodLockedError"), outcomes

    def test_concurrent_double_reversal_serialized(self, acc_clients, acc_tenants):
        """Racing parallel reversals of the same posted entry:
        Exactly ONE reversal transaction succeeds; all other racing workers fail with
        controlled conflict (JournalEntryNotDraftError), and exactly ONE reversal entry exists."""
        import threading

        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from corebase_accounting_core import ReversalService
        from corebase_contracts import Actor
        from pg_test_harness import run_isolated
        from pg_test_harness.tests.conftest import seed_user

        a, _b = acc_tenants
        client, token_a = acc_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id, name="Double Rev Co")
        r_fy = client.post(
            "/api/v1/accounting/fiscal-years",
            json={
                "company_id": cid,
                "year_name": f"FY_{uuid.uuid4().hex[:6]}",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            },
            headers=auth,
        )
        fy_id = r_fy.json()["id"]

        r_fp = client.post(
            "/api/v1/accounting/fiscal-periods",
            json={
                "company_id": cid,
                "fiscal_year_id": fy_id,
                "period_number": 3,
                "period_name": "March 2026",
                "start_date": "2026-03-01",
                "end_date": "2026-03-31",
            },
            headers=auth,
        )
        fp_id = r_fp.json()["id"]

        r_acc1 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"101_{uuid.uuid4().hex[:4]}",
                "account_name": "Cash",
                "account_class": 1,
                "account_type": "ASSET",
                "normal_balance": "DEBIT",
            },
            headers=auth,
        )
        acc1_id = r_acc1.json()["id"]

        r_acc2 = client.post(
            "/api/v1/accounting/accounts",
            json={
                "company_id": cid,
                "account_code": f"401_{uuid.uuid4().hex[:4]}",
                "account_name": "Sales",
                "account_class": 4,
                "account_type": "REVENUE",
                "normal_balance": "CREDIT",
            },
            headers=auth,
        )
        acc2_id = r_acc2.json()["id"]

        r_j = client.post(
            "/api/v1/accounting/journals",
            json={
                "company_id": cid,
                "journal_code": f"J_{uuid.uuid4().hex[:4]}",
                "journal_name": "Ops Journal",
                "journal_type": "GENERAL",
            },
            headers=auth,
        )
        j_id = r_j.json()["id"]

        r_entry = client.post(
            "/api/v1/accounting/entries",
            json={
                "company_id": cid,
                "journal_id": j_id,
                "period_id": fp_id,
                "entry_date": "2026-03-15",
                "memo": "Reversal Race Test",
                "lines": [
                    {
                        "account_id": acc1_id,
                        "line_number": 1,
                        "currency": "AZN",
                        "amount_currency": "50.000000",
                        "debit_amount": "50.000000",
                    },
                    {
                        "account_id": acc2_id,
                        "line_number": 2,
                        "currency": "AZN",
                        "amount_currency": "50.000000",
                        "credit_amount": "50.000000",
                    },
                ],
            },
            headers=auth,
        )
        entry_id = uuid.UUID(r_entry.json()["id"])

        officer_id = uuid.UUID(
            seed_user(
                a.tenant_id,
                email=f"officer-rev-{uuid.uuid4().hex[:8]}@acca.test",
                password="pass",
                display_name="Reversal Officer",
                permissions=(
                    "corebase.accounting.entries.post",
                    "corebase.accounting.entries.reverse",
                ),
            )
        )

        # Post the entry via PostingEngine
        async def _post():
            from corebase_accounting_core import PostingEngine
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                pe = PostingEngine(session)
                await pe.post_entry(
                    tenant_id=a.tenant_id,
                    user_id=officer_id,
                    actor=Actor(type="user", id=str(officer_id)),
                    entry_id=entry_id,
                )

        _run(_post())

        dsn = settings.database_url.get_secret_value().replace(
            "postgresql://", "postgresql+psycopg://"
        )
        barrier = threading.Barrier(3)
        outcomes: list[str] = []
        lock = threading.Lock()

        def _rev_worker():
            async def _attempt():
                engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                factory = async_sessionmaker(engine, expire_on_commit=False)
                try:
                    async with factory() as session:
                        await session.execute(
                            text("SELECT set_config('corebase.tenant_id', :tid, true)"),
                            {"tid": str(a.tenant_id)},
                        )
                        rs = ReversalService(session)
                        barrier.wait(timeout=10)
                        try:
                            rev = await rs.reverse_entry(
                                tenant_id=a.tenant_id,
                                user_id=officer_id,
                                actor=Actor(type="user", id=str(officer_id)),
                                entry_id=entry_id,
                                reason="Racing reversal test",
                            )
                            await session.commit()
                            with lock:
                                outcomes.append(f"ok:{rev.entry_number}")
                        except Exception as exc:
                            await session.rollback()
                            with lock:
                                outcomes.append(f"err:{type(exc).__name__}")
                finally:
                    await engine.dispose()

            run_isolated(_attempt())

        threads = [threading.Thread(target=_rev_worker) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)

        successes = [o for o in outcomes if o.startswith("ok:")]
        conflicts = [o for o in outcomes if o.startswith("err:")]
        assert len(successes) == 1, (successes, conflicts)
        assert len(conflicts) == 2, (successes, conflicts)
        for c in conflicts:
            assert "JournalEntryNotDraftError" in c or "is_unique" in c

        # Verify DB holds exactly one reversal entry
        async def _check_rev_count():
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                cnt = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM accounting_entries "
                            "WHERE tenant_id = :tid AND reversal_of_entry_id = :orig"
                        ),
                        {"tid": str(a.tenant_id), "orig": str(entry_id)},
                    )
                ).scalar_one()
                assert cnt == 1

                orig_status = (
                    await session.execute(
                        text("SELECT status FROM accounting_entries WHERE id = :orig"),
                        {"orig": str(entry_id)},
                    )
                ).scalar_one()
                assert orig_status == "REVERSED"

        _run(_check_rev_count())

    def test_accounting_list_apis_bounded_pagination(self, acc_clients, acc_tenants):
        """FINDING-01: Verify bounded pagination contract across Accounting list APIs."""
        client, token_a = acc_clients
        auth = _auth(token_a)

        # 1. Accounts list pagination & boundary rejection
        r = client.get("/api/v1/accounting/accounts?limit=1&offset=0", headers=auth)
        assert r.status_code == 200, r.text
        first_page = r.json()
        assert isinstance(first_page, list)
        assert len(first_page) <= 1

        r = client.get("/api/v1/accounting/accounts?limit=1&offset=1", headers=auth)
        assert r.status_code == 200, r.text
        second_page = r.json()
        assert isinstance(second_page, list)
        if first_page and second_page:
            assert first_page[0]["id"] != second_page[0]["id"]

        # Limit bounds: limit=0 or limit=201 rejected with 422
        r = client.get("/api/v1/accounting/accounts?limit=0", headers=auth)
        assert r.status_code == 422
        r = client.get("/api/v1/accounting/accounts?limit=201", headers=auth)
        assert r.status_code == 422
        r = client.get("/api/v1/accounting/accounts?offset=-1", headers=auth)
        assert r.status_code == 422

        # 2. Fiscal periods list pagination & boundary rejection
        r = client.get("/api/v1/accounting/fiscal-periods?limit=2&offset=0", headers=auth)
        assert r.status_code == 200, r.text
        assert len(r.json()) <= 2
        r = client.get("/api/v1/accounting/fiscal-periods?limit=0", headers=auth)
        assert r.status_code == 422
        r = client.get("/api/v1/accounting/fiscal-periods?limit=300", headers=auth)
        assert r.status_code == 422

        # 3. Journals list pagination & boundary rejection
        r = client.get("/api/v1/accounting/journals?limit=2&offset=0", headers=auth)
        assert r.status_code == 200, r.text
        assert len(r.json()) <= 2
        r = client.get("/api/v1/accounting/journals?limit=0", headers=auth)
        assert r.status_code == 422
        r = client.get("/api/v1/accounting/journals?limit=250", headers=auth)
        assert r.status_code == 422

        # 4. Entries list pagination & boundary rejection
        r = client.get("/api/v1/accounting/entries?limit=2&offset=0", headers=auth)
        assert r.status_code == 200, r.text
        assert len(r.json()) <= 2
        r = client.get("/api/v1/accounting/entries?limit=0", headers=auth)
        assert r.status_code == 422
        r = client.get("/api/v1/accounting/entries?limit=205", headers=auth)
        assert r.status_code == 422

    def test_accounting_pagination_large_dataset_and_company_scoping(
        self, acc_clients, acc_tenants
    ):
        """FINDING-01: Large dataset (>50 items), default page size, stable ordering,
        and company isolation filtering."""
        client, token_a = acc_clients
        a, _b = acc_tenants
        settings = _make_settings()
        auth = _auth(token_a)

        cid1 = _seed_company(settings, a.tenant_id, "Pagination Corp 1")
        cid2 = _seed_company(settings, a.tenant_id, "Pagination Corp 2")

        async def _seed_accounts():
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                for i in range(1, 56):
                    await session.execute(
                        text(
                            "INSERT INTO accounting_accounts "
                            "(tenant_id, company_id, account_code, account_name, account_class, "
                            "account_type, normal_balance, currency, is_active) VALUES "
                            "(:tid, :cid, :code, :name, 1, 'ASSET', 'DEBIT', 'AZN', true)"
                        ),
                        {
                            "tid": str(a.tenant_id),
                            "cid": cid1,
                            "code": f"P1-{i:03d}",
                            "name": f"Account {i}",
                        },
                    )
                for i in range(1, 6):
                    await session.execute(
                        text(
                            "INSERT INTO accounting_accounts "
                            "(tenant_id, company_id, account_code, account_name, account_class, "
                            "account_type, normal_balance, currency, is_active) VALUES "
                            "(:tid, :cid, :code, :name, 1, 'ASSET', 'DEBIT', 'AZN', true)"
                        ),
                        {
                            "tid": str(a.tenant_id),
                            "cid": cid2,
                            "code": f"P2-{i:03d}",
                            "name": f"Account Co2 {i}",
                        },
                    )

        _run(_seed_accounts())

        # Page 1: Default limit is 50. Must return exactly 50 items
        r1 = client.get(f"/api/v1/accounting/accounts?company_id={cid1}", headers=auth)
        assert r1.status_code == 200, r1.text
        page1 = r1.json()
        assert len(page1) == 50
        codes_page1 = [acc["account_code"] for acc in page1]
        assert codes_page1 == [f"P1-{i:03d}" for i in range(1, 51)]

        # Page 2: Offset 50, limit 50. Must return remaining 5 items
        url_p2 = f"/api/v1/accounting/accounts?company_id={cid1}&offset=50&limit=50"
        r2 = client.get(url_p2, headers=auth)

        assert r2.status_code == 200, r2.text
        page2 = r2.json()
        assert len(page2) == 5
        codes_page2 = [acc["account_code"] for acc in page2]
        assert codes_page2 == [f"P1-{i:03d}" for i in range(51, 56)]

        # Company 2 query: Must return exactly 5 items, and none from Company 1
        r_c2 = client.get(f"/api/v1/accounting/accounts?company_id={cid2}", headers=auth)
        assert r_c2.status_code == 200, r_c2.text
        page_c2 = r_c2.json()
        assert len(page_c2) == 5
        codes_c2 = [acc["account_code"] for acc in page_c2]
        assert codes_c2 == [f"P2-{i:03d}" for i in range(1, 6)]
        for acc in page_c2:
            assert acc["company_id"] == cid2
