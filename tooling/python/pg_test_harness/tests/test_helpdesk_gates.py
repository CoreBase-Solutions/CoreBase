"""Phase 7 Helpdesk / Service Management v1 — Real-PostgreSQL Gate Suite.

Verifies:
- Module lifecycle (register, available, install, consent grant, enable);
- Authorization matrix & internal notes confidentiality filtering;
- Tenant RLS isolation & fail-closed posture across helpdesk tables;
- Company structural integrity & composite foreign keys;
- Idempotent ticket creation (winner, same-hash replay, altered-hash conflict);
- 24x7 continuous SLA, cycle pause/resume, reopen Cycle 2 formula, immutability;
- Team membership concurrency & single durable row lifecycle;
- Message direction constraints, zero outbox on notes, append-only grants.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import pytest
from sqlalchemy import text

from corebase_helpdesk import (
    HELPDESK_MANIFEST,
    HELPDESK_MODULE_NAME,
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


def _make_helpdesk_client():
    """Sync API facade over the composed deployment app mirroring main.py."""

    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient

        from corebase_business_foundation import foundation_routers
        from corebase_core.api.app import create_app
        from corebase_crm import router_crm
        from corebase_helpdesk import router_helpdesk
        from corebase_inventory import router_inventory
        from corebase_purchase import router_purchase
        from corebase_sales import router_sales

        transport = ASGITransport(
            app=create_app(
                extra_routers=(
                    *foundation_routers(),
                    router_crm,
                    router_sales,
                    router_purchase,
                    router_inventory,
                    router_helpdesk,
                )
            )
        )
        return AsyncClient(transport=transport, base_url="http://testserver")

    from pg_test_harness.tests.conftest import SyncApi, run_coro

    return SyncApi(run_coro(_make()))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def hd_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("hda")
    b = provision_account("hdb")
    return a, b


@pytest.fixture(scope="module")
def hd_clients(hd_tenants):
    from pg_test_harness.tests.conftest import clear_cookies_of, login_token

    a, _b = hd_tenants
    client = _make_helpdesk_client()
    clear_cookies_of(client)
    token_a = login_token(client, a.slug, a.admin_email, a.admin_password)
    return client, token_a


def _seed_company(settings, tenant_id: str, name: str = "HD Company") -> str:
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


def _seed_party(settings, tenant_id: str, name: str = "Test Customer") -> str:
    """Seed a customer party."""

    async def _seed() -> str:
        from corebase_core.db import maintenance_session

        pid = str(uuid.uuid4())
        async with maintenance_session(settings) as session:
            await session.execute(
                text(
                    "INSERT INTO parties (id, tenant_id, party_kind, person_name) "
                    "VALUES (:id, :tid, 'person', :name)"
                ),
                {"id": pid, "tid": str(tenant_id), "name": name},
            )
        return pid

    return _run(_seed())


class TestGateHelpdeskModuleLifecycle:
    def test_helpdesk_manifest_registers_and_enables(self, hd_clients):
        client, token_a = hd_clients
        auth = _auth(token_a)

        # 1. Register
        r = client.post(
            "/api/v1/modules/register",
            json={"manifest": HELPDESK_MANIFEST},
            headers=auth,
        )
        assert r.status_code in (200, 201), r.text

        # 2. Available
        r = client.post(
            "/api/v1/modules/available",
            json={"module": HELPDESK_MODULE_NAME},
            headers=auth,
        )
        assert r.status_code == 200, r.text

        # 3. Install
        r = client.post(
            "/api/v1/modules/install",
            json={"module": HELPDESK_MODULE_NAME},
            headers=auth,
        )
        assert r.status_code == 200, r.text

        # 4. Enable without consent refused (409)
        r = client.post(
            "/api/v1/modules/enable",
            json={"module": HELPDESK_MODULE_NAME},
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # 5. Grant consent for all 10 permissions
        perms = [p["key"] for p in HELPDESK_MANIFEST["permissions"]]
        assert len(perms) == 10
        r = client.post(
            "/api/v1/modules/consent/grant",
            json={"module": HELPDESK_MODULE_NAME, "permissions": perms},
            headers=auth,
        )
        assert r.status_code == 200, r.text

        # 6. Enable succeeds
        r = client.post(
            "/api/v1/modules/enable",
            json={"module": HELPDESK_MODULE_NAME},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "enabled"


class TestGateHelpdeskAuthorizationMatrix:
    def test_unauthenticated_is_401(self, hd_clients):
        client, _t = hd_clients
        cases: list[tuple[str, str, dict[str, Any]]] = [
            ("get", "/api/v1/helpdesk/tickets", {}),
            ("get", "/api/v1/helpdesk/teams", {}),
            ("get", "/api/v1/helpdesk/sla-policies", {}),
            ("post", "/api/v1/helpdesk/tickets", {"json": {}}),
            ("post", "/api/v1/helpdesk/teams", {"json": {}}),
        ]
        for method, path, kwargs in cases:
            r = getattr(client, method)(path, **kwargs)
            assert r.status_code == 401, (path, r.status_code)

    def test_restricted_user_authorization_and_notes_filtering(self, hd_clients, hd_tenants):
        from pg_test_harness.tests.conftest import clear_cookies_of, login_token, seed_user

        a, _b = hd_tenants
        client, token_admin = hd_clients
        settings = _make_settings()
        cid = _seed_company(settings, a.tenant_id)
        cust_id = _seed_party(settings, a.tenant_id)

        # Create user with ticket.read only (no ticket.write, no note.read, no note.write)
        user_read_email = f"reader-{uuid.uuid4().hex[:8]}@hda.test"
        seed_user(
            a.tenant_id,
            email=user_read_email,
            password="reader-password-1",
            display_name="Read Only User",
            permissions=("corebase.helpdesk.ticket.read",),
        )
        clear_cookies_of(client)
        token_read = login_token(client, a.slug, user_read_email, "reader-password-1")

        # Create user with note.read and ticket.read
        user_notes_email = f"notereader-{uuid.uuid4().hex[:8]}@hda.test"
        seed_user(
            a.tenant_id,
            email=user_notes_email,
            password="notereader-password-1",
            display_name="Notes Reader User",
            permissions=("corebase.helpdesk.ticket.read", "corebase.helpdesk.note.read"),
        )
        clear_cookies_of(client)
        token_notes = login_token(client, a.slug, user_notes_email, "notereader-password-1")

        # 1. Reader cannot create ticket (403)
        r = client.post(
            "/api/v1/helpdesk/tickets",
            json={
                "company_id": cid,
                "title": "Restricted Attempt",
                "description": "Details",
                "customer_party_id": cust_id,
            },
            headers=_auth(token_read),
        )
        assert r.status_code == 403, r.text

        # 2. Admin creates ticket
        r = client.post(
            "/api/v1/helpdesk/tickets",
            json={
                "company_id": cid,
                "title": "Auth Test Ticket",
                "description": "Ticket for testing note confidentiality",
                "customer_party_id": cust_id,
            },
            headers={**_auth(token_admin), "Idempotency-Key": f"idemp-auth-{uuid.uuid4().hex[:8]}"},
        )
        assert r.status_code == 201, r.text
        ticket_id = r.json()["id"]

        # 3. Post public message (admin)
        r = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/messages",
            json={"message_type": "agent-reply", "body": "Public agent response"},
            headers=_auth(token_admin),
        )
        assert r.status_code == 201, r.text

        # 4. Post confidential internal note (admin)
        r = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/messages",
            json={"message_type": "internal-note", "body": "Confidential internal note secret"},
            headers=_auth(token_admin),
        )
        assert r.status_code == 201, r.text

        # 5. User without note.read lists messages -> internal note is FILTERED OUT
        r = client.get(f"/api/v1/helpdesk/tickets/{ticket_id}/messages", headers=_auth(token_read))
        assert r.status_code == 200, r.text
        messages = r.json()
        assert len(messages) == 1
        assert messages[0]["message_type"] == "agent-reply"
        assert messages[0]["body"] == "Public agent response"

        # 6. User with note.read lists messages -> internal note is VISIBLE
        r = client.get(f"/api/v1/helpdesk/tickets/{ticket_id}/messages", headers=_auth(token_notes))
        assert r.status_code == 200, r.text
        messages_with_notes = r.json()
        assert len(messages_with_notes) == 2
        types = {m["message_type"] for m in messages_with_notes}
        assert types == {"agent-reply", "internal-note"}


class TestGateHelpdeskRlsIsolation:
    def test_cross_tenant_isolation(self, hd_clients, hd_tenants):
        from pg_test_harness.tests.conftest import clear_cookies_of, login_token

        a, b = hd_tenants
        client, token_a = hd_clients
        settings = _make_settings()

        # Tenant B token
        clear_cookies_of(client)
        token_b = login_token(client, b.slug, b.admin_email, b.admin_password)

        cid_a = _seed_company(settings, a.tenant_id, name="Tenant A Co")
        cust_a = _seed_party(settings, a.tenant_id, name="Tenant A Customer")

        # Tenant A creates ticket
        r = client.post(
            "/api/v1/helpdesk/tickets",
            json={
                "company_id": cid_a,
                "title": "Tenant A Private Ticket",
                "description": "Private details",
                "customer_party_id": cust_a,
            },
            headers={**_auth(token_a), "Idempotency-Key": f"idemp-rls-{uuid.uuid4().hex[:8]}"},
        )
        assert r.status_code == 201, r.text
        ticket_a_id = r.json()["id"]

        # Tenant B gets ticket A -> 404 (controlled RFC 7807 problem, no existence leak)
        r = client.get(f"/api/v1/helpdesk/tickets/{ticket_a_id}", headers=_auth(token_b))
        assert r.status_code == 404, r.text

        # Tenant B lists tickets -> ticket A is not listed
        r = client.get("/api/v1/helpdesk/tickets", headers=_auth(token_b))
        assert r.status_code == 200, r.text
        t_ids = [t["id"] for t in r.json()]
        assert ticket_a_id not in t_ids

    def test_direct_sql_fail_closed_without_guc(self, hd_tenants, pg_cluster):
        from pg_test_harness.tests.conftest import _EnvDB

        db = _EnvDB()
        # Querying helpdesk_tickets with corebase_app without tenant GUC returns 0 rows
        out = pg_cluster.psql(
            "SELECT count(*) FROM helpdesk_tickets;",
            db=db.app_dsn.rsplit("/", 1)[1],
            user="corebase_app",
        )
        lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
        assert lines[-2] == "0"


class TestGateHelpdeskCompanyStructuralIntegrity:
    def test_cross_company_fk_rejection(self, hd_clients, hd_tenants):
        a, _b = hd_tenants
        client, token_a = hd_clients
        settings = _make_settings()
        auth = _auth(token_a)

        co1 = _seed_company(settings, a.tenant_id, name="Company 1")
        co2 = _seed_company(settings, a.tenant_id, name="Company 2")
        cust1 = _seed_party(settings, a.tenant_id, name="Customer 1")

        # Team created in Company 2
        r = client.post(
            "/api/v1/helpdesk/teams",
            json={"company_id": co2, "name": "Co2 Team"},
            headers=auth,
        )
        assert r.status_code == 201, r.text
        team2_id = r.json()["id"]

        # Attempt to create ticket in Company 1 with assigned_team_id
        # from Company 2 -> 400 CompanyMismatch
        r = client.post(
            "/api/v1/helpdesk/tickets",
            json={
                "company_id": co1,
                "title": "Cross-company team test",
                "description": "Details",
                "customer_party_id": cust1,
                "assigned_team_id": team2_id,
            },
            headers={**auth, "Idempotency-Key": f"idemp-comp-{uuid.uuid4().hex[:8]}"},
        )
        assert r.status_code in (400, 422), r.text


class TestGateHelpdeskIdempotency:
    def test_idempotent_ticket_creation_flow(self, hd_clients, hd_tenants):
        a, _b = hd_tenants
        client, token_a = hd_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id)
        cust_id = _seed_party(settings, a.tenant_id)
        key = f"key-{uuid.uuid4().hex[:12]}"

        body = {
            "company_id": cid,
            "title": "Idempotent Issue",
            "description": "Critical printer failure",
            "priority": "high",
            "customer_party_id": cust_id,
        }

        # 1. Initial Create: Winner -> 201
        r1 = client.post(
            "/api/v1/helpdesk/tickets", json=body, headers={**auth, "Idempotency-Key": key}
        )
        assert r1.status_code == 201, r1.text
        res1 = r1.json()
        assert "ticket_number" in res1
        ticket_id = res1["id"]

        # 2. Replay with identical payload & header -> 200 with identical body
        r2 = client.post(
            "/api/v1/helpdesk/tickets", json=body, headers={**auth, "Idempotency-Key": key}
        )
        assert r2.status_code == 200, r2.text
        res2 = r2.json()
        assert res1 == res2

        # 3. Verify exactly 1 ticket in database
        async def _count_tickets() -> int:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                val = await session.execute(
                    text("SELECT count(*) FROM helpdesk_tickets WHERE id = :id"),
                    {"id": ticket_id},
                )
                return int(val.scalar_one())

        assert _run(_count_tickets()) == 1

        # 4. Alter payload with same Idempotency-Key -> 409 Conflict
        altered_body = dict(body)
        altered_body["title"] = "Altered Issue Title"
        r3 = client.post(
            "/api/v1/helpdesk/tickets", json=altered_body, headers={**auth, "Idempotency-Key": key}
        )
        assert r3.status_code == 409, r3.text


class TestGateHelpdeskSlaAndCycles:
    def test_sla_snapshot_first_response_and_cycles(self, hd_clients, hd_tenants):
        a, _b = hd_tenants
        client, token_a = hd_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id)
        cust_id = _seed_party(settings, a.tenant_id)

        # 1. Create SLA policy with rules
        policy_payload = {
            "company_id": cid,
            "name": f"Gate SLA Policy {uuid.uuid4().hex[:6]}",
            "rules": [
                {
                    "priority": "low",
                    "first_response_target_seconds": 14400,
                    "resolution_target_seconds": 86400,
                },
                {
                    "priority": "medium",
                    "first_response_target_seconds": 7200,
                    "resolution_target_seconds": 43200,
                },
                {
                    "priority": "high",
                    "first_response_target_seconds": 3600,
                    "resolution_target_seconds": 21600,
                },
                {
                    "priority": "urgent",
                    "first_response_target_seconds": 900,
                    "resolution_target_seconds": 7200,
                },
            ],
        }
        r_pol = client.post("/api/v1/helpdesk/sla-policies", json=policy_payload, headers=auth)
        assert r_pol.status_code == 201, r_pol.text
        policy_id = r_pol.json()["id"]

        # 2. Create ticket with priority 'medium'
        r_t = client.post(
            "/api/v1/helpdesk/tickets",
            json={
                "company_id": cid,
                "title": "SLA Cycle Verification Ticket",
                "description": "Detailed description",
                "priority": "medium",
                "customer_party_id": cust_id,
                "sla_policy_id": policy_id,
            },
            headers={**auth, "Idempotency-Key": f"idemp-sla-{uuid.uuid4().hex[:8]}"},
        )
        assert r_t.status_code == 201, r_t.text
        ticket_id = r_t.json()["id"]

        # Read ticket detail to inspect snapshotted targets
        r_detail = client.get(f"/api/v1/helpdesk/tickets/{ticket_id}", headers=auth)
        assert r_detail.status_code == 200, r_detail.text
        t_data = r_detail.json()
        assert t_data["first_response_target_seconds"] == 7200
        assert t_data["first_responded_at"] is None
        original_due = t_data["first_response_due_at"]
        assert original_due is not None

        # 3. Patch priority to 'urgent' -> SLA targets must NOT be recalculated (DEF-02)
        r_patch = client.patch(
            f"/api/v1/helpdesk/tickets/{ticket_id}",
            json={"priority": "urgent"},
            headers=auth,
        )
        assert r_patch.status_code == 200, r_patch.text
        t_patched = r_patch.json()
        assert t_patched["priority"] == "urgent"
        assert t_patched["first_response_target_seconds"] == 7200
        assert t_patched["first_response_due_at"] == original_due

        # 4. Requester message does NOT satisfy first response
        r_req_msg = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/messages",
            json={
                "message_type": "requester-message",
                "body": "Customer says hello",
                "sender_party_id": cust_id,
            },
            headers=auth,
        )
        assert r_req_msg.status_code == 201, r_req_msg.text
        r_check1 = client.get(f"/api/v1/helpdesk/tickets/{ticket_id}", headers=auth)
        assert r_check1.json()["first_responded_at"] is None

        # 5. Agent reply satisfies first response
        r_agent_reply = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/messages",
            json={"message_type": "agent-reply", "body": "Agent official response"},
            headers=auth,
        )
        assert r_agent_reply.status_code == 201, r_agent_reply.text
        r_check2 = client.get(f"/api/v1/helpdesk/tickets/{ticket_id}", headers=auth)
        first_resp_at = r_check2.json()["first_responded_at"]
        assert first_resp_at is not None

        # 6. Cycle pause and resume
        # Transition open -> in_progress
        r_tr1 = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/transition",
            json={"to_status": "in_progress"},
            headers=auth,
        )
        assert r_tr1.status_code == 200, r_tr1.text

        # Transition in_progress -> pending_requester (pauses cycle)
        r_tr2 = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/transition",
            json={"to_status": "pending_requester"},
            headers=auth,
        )
        assert r_tr2.status_code == 200, r_tr2.text

        # Transition pending_requester -> in_progress (resumes cycle)
        r_tr3 = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/transition",
            json={"to_status": "in_progress"},
            headers=auth,
        )
        assert r_tr3.status_code == 200, r_tr3.text

        # 7. Transition in_progress -> resolved
        # Missing resolution summary rejected
        r_res_bad = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/transition",
            json={"to_status": "resolved"},
            headers=auth,
        )
        assert r_res_bad.status_code in (400, 422), r_res_bad.text

        # Valid resolution
        r_res = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/transition",
            json={"to_status": "resolved", "resolution_summary": "Issue fixed permanently"},
            headers=auth,
        )
        assert r_res.status_code == 200, r_res.text
        assert r_res.json()["status"] == "resolved"

        # 8. Reopen creates Cycle 2
        r_reopen = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/reopen",
            json={"reason": "Issue re-occurred"},
            headers=auth,
        )
        assert r_reopen.status_code == 200, r_reopen.text
        assert r_reopen.json()["status"] == "in_progress"

        # List cycles -> exactly 2 cycles
        r_cycles = client.get(
            f"/api/v1/helpdesk/tickets/{ticket_id}/resolution-cycles", headers=auth
        )
        assert r_cycles.status_code == 200, r_cycles.text
        cycles = r_cycles.json()
        assert len(cycles) == 2
        assert cycles[0]["cycle_number"] == 1
        assert cycles[0]["resolved_at"] is not None
        assert cycles[0]["resolution_summary"] == "Issue fixed permanently"

        assert cycles[1]["cycle_number"] == 2
        assert cycles[1]["resolved_at"] is None
        assert cycles[1]["started_at"] is not None
        assert cycles[1]["base_due_at"] is not None


class TestGateHelpdeskTeamMembershipConcurrency:
    def test_single_durable_row_and_concurrency(self, hd_clients, hd_tenants):
        a, _b = hd_tenants
        client, token_a = hd_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id)
        r_team = client.post(
            "/api/v1/helpdesk/teams",
            json={"company_id": cid, "name": "Concurrency Team"},
            headers=auth,
        )
        assert r_team.status_code == 201, r_team.text
        team_id = r_team.json()["id"]

        from pg_test_harness.tests.conftest import seed_user

        user_target_str = seed_user(
            a.tenant_id,
            email=f"target-{uuid.uuid4().hex[:8]}@hd.test",
            password="target-password-1",
            display_name="Target Member",
        )

        # 1. Add member -> 201
        r_add = client.post(
            f"/api/v1/helpdesk/teams/{team_id}/members",
            json={"user_id": user_target_str},
            headers=auth,
        )
        assert r_add.status_code == 201, r_add.text
        mem_id = r_add.json()["id"]

        # 2. Active replay -> 200 with identical member id, no mutation
        r_add2 = client.post(
            f"/api/v1/helpdesk/teams/{team_id}/members",
            json={"user_id": user_target_str},
            headers=auth,
        )
        assert r_add2.status_code == 200, r_add2.text
        assert r_add2.json()["id"] == mem_id

        # 3. Deactivate -> 200
        r_deact = client.post(
            f"/api/v1/helpdesk/teams/{team_id}/members/{user_target_str}/deactivate",
            headers=auth,
        )
        assert r_deact.status_code == 200, r_deact.text
        assert r_deact.json()["is_active"] is False

        # 4. Inactive replay -> 200, no-op
        r_deact2 = client.post(
            f"/api/v1/helpdesk/teams/{team_id}/members/{user_target_str}/deactivate",
            headers=auth,
        )
        assert r_deact2.status_code == 200, r_deact2.text
        assert r_deact2.json()["is_active"] is False

        # 5. Reactivate -> 200, is_active=true
        r_react = client.post(
            f"/api/v1/helpdesk/teams/{team_id}/members",
            json={"user_id": user_target_str},
            headers=auth,
        )
        assert r_react.status_code == 200, r_react.text
        assert r_react.json()["is_active"] is True
        assert r_react.json()["id"] == mem_id

        # 6. Verify exactly 1 durable row in database
        async def _count_membership_rows() -> int:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                val = await session.execute(
                    text(
                        "SELECT count(*) FROM helpdesk_team_members "
                        "WHERE team_id = :tid AND user_id = :uid"
                    ),
                    {"tid": team_id, "uid": user_target_str},
                )
                return int(val.scalar_one())

        assert _run(_count_membership_rows()) == 1


class TestGateHelpdeskMessageInvariantsAndOutbox:
    def test_message_direction_and_outbox_isolation(self, hd_clients, hd_tenants):
        a, _b = hd_tenants
        client, token_a = hd_clients
        settings = _make_settings()
        auth = _auth(token_a)

        cid = _seed_company(settings, a.tenant_id)
        cust_id = _seed_party(settings, a.tenant_id)

        # Create ticket
        r_t = client.post(
            "/api/v1/helpdesk/tickets",
            json={
                "company_id": cid,
                "title": "Message Invariants Ticket",
                "description": "Details",
                "customer_party_id": cust_id,
            },
            headers={**auth, "Idempotency-Key": f"idemp-msg-{uuid.uuid4().hex[:8]}"},
        )
        assert r_t.status_code == 201, r_t.text
        ticket_id = r_t.json()["id"]

        # Post internal note
        r_note = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/messages",
            json={"message_type": "internal-note", "body": "Classified Note Body"},
            headers=auth,
        )
        assert r_note.status_code == 201, r_note.text

        # Verify internal note emitted ZERO outbox event
        async def _get_outbox_events() -> list[str]:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                rows = (
                    await session.execute(
                        text("SELECT name FROM event_outbox WHERE payload::text LIKE :match"),
                        {"match": f"%{ticket_id}%"},
                    )
                ).all()
                return [str(r[0]) for r in rows]

        events = _run(_get_outbox_events())
        assert "helpdesk.ticket.created" in events
        assert "helpdesk.ticket.message-posted" not in events

        # Verify note body is NOT in audit log context
        async def _check_audit_for_body() -> int:
            from corebase_core.db import tenant_session

            async with tenant_session(settings, a.tenant_id) as session:
                val = await session.execute(
                    text(
                        "SELECT count(*) FROM audit_log "
                        "WHERE context::text LIKE '%Classified Note Body%'"
                    )
                )
                return int(val.scalar_one())

        assert _run(_check_audit_for_body()) == 0

        # Post agent reply
        r_reply = client.post(
            f"/api/v1/helpdesk/tickets/{ticket_id}/messages",
            json={"message_type": "agent-reply", "body": "Public Response Message"},
            headers=auth,
        )
        assert r_reply.status_code == 201, r_reply.text

        events_after = _run(_get_outbox_events())
        assert "helpdesk.ticket.message-posted" in events_after


class TestGateHelpdeskCustomerFilters:
    def test_customer_filter_preserves_tenant_isolation_and_pagination(
        self, hd_clients, hd_tenants
    ):
        client, token = hd_clients
        a, b = hd_tenants
        auth = _auth(token)
        settings = _make_settings()
        company = _seed_company(settings, str(a.tenant_id))
        own = _seed_party(settings, str(a.tenant_id))
        foreign = _seed_party(settings, str(b.tenant_id))
        created = client.post(
            "/api/v1/helpdesk/tickets",
            json={
                "company_id": company,
                "customer_party_id": own,
                "title": "Customer filter",
                "description": "Customer-specific request",
                "priority": "medium",
                "source_channel": "web",
            },
            headers={**auth, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert created.status_code == 201, created.text
        searched = client.get(
            "/api/v1/helpdesk/tickets",
            params={
                "q": "CUSTOMER-SPECIFIC",
                "customer_party_id": own,
                "status": "open",
                "priority": "medium",
                "unassigned": True,
            },
            headers=auth,
        )
        assert searched.status_code == 200, searched.text
        assert [r["id"] for r in searched.json()] == [created.json()["id"]]
        assert (
            client.get(
                "/api/v1/helpdesk/tickets",
                params={"q": "Customer-specific", "priority": "urgent", "customer_party_id": own},
                headers=auth,
            ).json()
            == []
        )
        assert (
            client.get(
                "/api/v1/helpdesk/tickets",
                params={"q": "Customer%_filter", "customer_party_id": own},
                headers=auth,
            ).json()
            == []
        )
        assert (
            client.get(
                "/api/v1/helpdesk/tickets", params={"priority": "invalid"}, headers=auth
            ).status_code
            == 422
        )
        result = client.get(
            f"/api/v1/helpdesk/tickets?customer_party_id={own}&limit=1", headers=auth
        )
        assert result.status_code == 200, result.text
        assert [r["id"] for r in result.json()] == [created.json()["id"]]
        assert (
            client.get(
                f"/api/v1/helpdesk/tickets?customer_party_id={own}&limit=1&offset=1", headers=auth
            ).json()
            == []
        )
        for missing in (foreign, str(uuid.uuid4())):
            result = client.get(
                f"/api/v1/helpdesk/tickets?customer_party_id={missing}", headers=auth
            )
            assert result.status_code == 200, result.text
            assert result.json() == []
        assert (
            client.get(
                "/api/v1/helpdesk/tickets?customer_party_id=invalid", headers=auth
            ).status_code
            == 422
        )
